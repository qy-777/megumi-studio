"""Portable world checks through the real compiler, seat sessions and replay."""
import base64
import io
import json
import zipfile

import pytest
import yaml
from fastapi.testclient import TestClient
from tests.session_driver import make
from megumi_studio.registry import load
from megumi.replay.bundle import import_bundle,replay_bundle,history_fingerprint
from megumi.kernel.sandbox import SandboxLimitError
from megumi_studio.services.simulate import load as read_local
from megumi_studio.server import worlds,storage
from megumi_studio.server.app import app

RAW="""rounds: 2
actors:
  sender: {budget: {slot: 1}, actions: [send]}
  reader: {budget: 0, actions: [idle]}
actions:
  - {id: send, cost: {slot: 1}, signal: 1}
  - {id: idle, cost: {slot: 0}, signal: null}
edges: [{source: sender, target: reader, detection: 1}]
noise: [1, 1, 1]
controls: {visibility: 1, verification: 0, audit: 0}
runtime: {allow_saves: true}
"""
UI="""ui:
  title: 单文件试验
  layout_preset: chat_feed
  action_tags: {send: broadcast}
  tuning:
    controls:
      vision: {label: 内容可见度, path: controls.visibility, default: 1}
"""


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(worlds,'WORLDS',tmp_path/'installed')
    monkeypatch.setattr(storage,'DB',tmp_path/'slots.sqlite')
    return TestClient(app)


def archive(entries):
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in entries.items():
            z.writestr(k,v)
    return data.getvalue()


def upload(c,name,body):
    return c.post('/api/worlds/import',content=body,headers={'x-filename':name})


def start(c,name='signal_lab'):
    result=c.post('/api/seats/start',json=dict(template=name,seats={'0':'human','1':'script'}))
    assert result.status_code==200,result.text
    return result.json()['session_id']


def move(c,sid,action):
    response=c.post('/api/seats/advance',json=dict(session_id=sid,actions={'0':[action]}))
    return json.loads(response.text.strip().splitlines()[-1][6:])


def local(path):
    env=make(path,role='sender')
    env.reset()
    assert ('send',) in env.legal_actions()
    env.step('send')
    assert env.legal_actions()==(('idle',),)
    env.step('idle')
    result=env.replay()
    assert result['world_id']==path.stem
    h=replay_bundle(import_bundle(result),env.bindings,config_hash=env.digest)
    assert history_fingerprint(h)==result['fingerprint']
    return result,h


@pytest.mark.parametrize('ui',['',UI])
def test_single_file_sdk_http_and_zip(client,tmp_path,monkeypatch,ui):
    path=tmp_path/'signal_lab.yml'
    path.write_text(RAW+ui,encoding='utf8')
    monkeypatch.chdir(tmp_path)
    expected,_=local(path.relative_to(tmp_path))
    s,u=read_local(path)
    assert u.title==('单文件试验' if ui else 'signal_lab')
    res=client.post('/api/worlds/import',json={'filename':path.name,
        'content':base64.b64encode(path.read_bytes()).decode()})
    assert res.status_code==200,res.text
    assert res.json()['ui']['protocol']['layout_preset']==('chat_feed' if ui else 'classic')
    assert (worlds.WORLDS/'signal_lab.yaml').is_file()
    sid=start(client)
    assert move(client,sid,'send')['state']=='PAUSED'
    actual=move(client,sid,'idle')['bundle']
    assert actual==expected
    for fmt in ('yaml','zip'):
        out=client.post('/api/worlds/export',json=dict(template='signal_lab',name='signal_lab',format=fmt))
        assert out.status_code==200,out.text[:150]
        monkeypatch.setattr(worlds,'WORLDS',tmp_path/fmt)
        assert upload(client,'signal_lab.'+fmt,out.content).status_code==200
        replay=client.post('/api/replay/import',json={'bundle':expected})
        assert replay.status_code==200,replay.text
        assert replay.json()['fingerprint']==expected['fingerprint']


@pytest.mark.parametrize('hook,decl',[('signal_lab.py',''),('hooks.py','engine: {resolver: "hooks:resolve"}\n'),
                                      ('side.py','hooks: side.py\n')])
def test_local_hook_identity_and_block(client,tmp_path,monkeypatch,hook,decl):
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    source=tmp_path/'signal_lab.yaml'
    source.write_text(RAW+decl+UI,encoding='utf8')
    marker=tmp_path/'ran'
    py=tmp_path/hook
    code=f"""from pathlib import Path
from megumi.kernel.defaults import StandardResolver
from megumi.kernel.protocols import StatePatch
Path({str(marker)!r}).touch()
def resolve(events,ctx):
    return (*StandardResolver()(events,ctx),StatePatch({{'marker':5}}))
"""
    py.write_text(code,encoding='utf8')
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    with pytest.raises(SandboxLimitError):
        load(source)
    r=client.post('/api/seats/start',json=dict(template='signal_lab',seats={'0':'human','1':'script'}))
    assert r.status_code==403 and not marker.exists()
    monkeypatch.delenv('MEGUMI_SANDBOX_MODE')
    assert worlds.read('signal_lab')['manifest']['hook_sha256'] and not marker.exists()
    report,h=local(source)
    assert h[-1].world_state.state['marker']==5 and marker.exists()
    sid=start(client)
    move(client,sid,'send')
    assert move(client,sid,'idle')['bundle']==report
    py.write_text(code.replace('marker\':5','marker\':7'),encoding='utf8')
    _,b,_,digest=load(source)
    with pytest.raises(ValueError,match='config hash mismatch'):
        replay_bundle(import_bundle(report),b,config_hash=digest)


def test_sandbox_pure_zip_is_ephemeral(client,monkeypatch):
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    assert upload(client,'a.zip',archive({'signal_lab.yaml':RAW+UI})).status_code==200
    sid=start(client)
    move(client,sid,'send')
    assert client.post('/api/seats/save',json=dict(session_id=sid)).json()['temporary']
    bundle=move(client,sid,'idle')['bundle']
    assert client.post('/api/replay/import',json={'bundle':bundle}).status_code==200
    assert client.post('/api/seats/load',json=dict(template='signal_lab')).status_code==200
    assert TestClient(app).post('/api/seats/load',json=dict(template='signal_lab')).status_code==404
    assert not (worlds.WORLDS/'signal_lab.yaml').exists()
    assert not storage.DB.exists()
    assert upload(client,'code.zip',archive({'code.yaml':RAW,'hooks.py':'raise RuntimeError'})).status_code==403
    assert upload(client,'code.yaml',RAW+'hooks: foo.py\n').status_code==403
    assert upload(client,'excess.yaml',RAW.replace('rounds: 2','rounds: 24')).status_code==400


def test_opt_in_slots(client,tmp_path):
    assert upload(client,'signal_lab.yaml',RAW+UI).status_code==200
    sid=start(client)
    assert client.post('/api/seats/save',json={'session_id':sid}).status_code==409
    move(client,sid,'send')
    assert client.post('/api/seats/save',json={'session_id':sid,'api_key':'not accepted'}).status_code==422
    assert client.post('/api/seats/save',json={'session_id':sid}).json()['next_step']==1
    ref=move(client,sid,'idle')['bundle']
    fresh=TestClient(app)
    saved=fresh.post('/api/seats/load',json=dict(template='signal_lab'))
    assert saved.status_code==200 and 'checkpoint' not in saved.text
    assert move(fresh,saved.json()['session_id'],'idle')['bundle']==ref
    file=worlds.WORLDS/'signal_lab.yaml'
    file.write_text(RAW+UI.replace('chat_feed','classic'),encoding='utf8')
    assert fresh.post('/api/seats/load',json=dict(template='signal_lab')).status_code==409
    assert upload(client,'closed.yaml',RAW.replace('true','false')).status_code==200
    closed=start(client,'closed')
    move(client,closed,'send')
    assert client.post('/api/seats/save',json=dict(session_id=closed)).status_code==403


def test_refuse_malformed(client):
    for bad in ('ui: 1','ui: {title: test, typo: 3}','hooks: ../unsafe.py',
                'engine: {resolver: "other:run"}','rounds: 1','extra: !!python/name:os.getcwd',
                'ui: {layout_preset: invalid}','ui: {roles: &a {sender: x}, actions: *a}'):
        assert upload(client,'bad.yaml',RAW+bad).status_code==422
    assert upload(client,'bad.zip',archive({'../leak.yaml':RAW})).status_code==422
    assert upload(client,'bad.yaml',RAW.replace('cost: {slot: 1}','cost: {slot: 0}')).status_code==422
    assert not (worlds.WORLDS/'bad.yaml').exists()



def test_directory_zip_and_legacy_replay(client,monkeypatch,tmp_path):
    contents={'world.yaml':RAW,'ui.yaml':UI.replace('ui:\n','')}
    assert upload(client,'signal_lab.zip',archive(contents)).status_code==200
    out=client.post('/api/worlds/export',json={'template':'signal_lab','format':'megumi'})
    assert out.status_code==200
    with zipfile.ZipFile(io.BytesIO(out.content)) as z:
        assert {'manifest.json','scenario.yaml','ui.yaml'}<=set(z.namelist())
    monkeypatch.setattr(worlds,'WORLDS',tmp_path/'legacy')
    assert upload(client,'data.megumi',out.content).status_code==200
    sid=start(client)
    move(client,sid,'send')
    bundle=move(client,sid,'idle')['bundle']
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    monkeypatch.setattr(worlds,'WORLDS',tmp_path/'public')
    assert upload(client,'data.zip',out.content).status_code==200
    assert client.post('/api/replay/import',json={'bundle':bundle}).status_code==200
    assert not worlds.WORLDS.exists()


def test_tampered_slot_and_config_hash(client):
    assert upload(client,'signal_lab.yaml',RAW+UI).status_code==200
    sid=start(client)
    move(client,sid,'send')
    assert client.post('/api/seats/save',json=dict(session_id=sid)).status_code==200
    with storage.open_db() as db:
        saved=json.loads(db.execute('SELECT data FROM seat_saves').fetchone()[0])
        assert 'credentials' not in str(saved) and 'rationale' not in str(saved)
        saved['data']['checkpoint']['counters']['calls']+=1
        db.execute('UPDATE seat_saves SET data=?',(json.dumps(saved),))
    assert client.post('/api/seats/load',json={'template':'signal_lab'}).status_code==409
    original=move(client,sid,'idle')['bundle']
    (worlds.WORLDS/'signal_lab.yaml').write_text(RAW+UI.replace('chat_feed','classic'),encoding='utf8')
    assert client.post('/api/replay/import',json={'bundle':original}).status_code>=400
