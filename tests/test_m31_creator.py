import json
import subprocess
import sys

import pytest
from tests.test_single_mod import RAW, UI, archive, client, local, move, start, upload
from megumi_studio.registry import load
from megumi.runtime.session import Session
from megumi.policies.seats import ScriptSeat
from megumi.replay.bundle import history_fingerprint


def test_sdk_data_formats_and_browser_identity(tmp_path, client):
    directory = tmp_path/'signal_lab'
    directory.mkdir()
    contents = {'world.yaml':RAW, 'ui.yaml':UI.partition('\n')[2]}
    for key,text in contents.items():
        (directory/key).write_text(text,'utf8')
    paths=[directory]
    for ext,data in [('yaml',(RAW+UI).encode()), ('zip',archive(contents)),
                     ('megumi',archive({'signal_lab.yml':RAW+UI}))]:
        path=directory.with_suffix('.'+ext)
        path.write_bytes(data)
        paths.append(path)
    bundles=[local(path)[0] for path in paths]
    assert len({x['config_hash'] for x in bundles})==1
    assert len({x['fingerprint'] for x in bundles})==1
    assert upload(client,'signal_lab.zip',archive(contents)).status_code==200
    def identity(value):
        return client.post('/api/worlds/identity',json={'template':'signal_lab','settings':{'vision':value}}).json()
    assert identity(1)['physics']==load(directory)[1].meta['physics_hash']
    assert identity(1)['physics']!=identity(0)['physics']
    assert identity(1)['identities']==identity(0)['identities']


def test_archive_rejects_traversal_code_and_alias(tmp_path):
    path=tmp_path/'trial.zip'
    for members in [{'../a.yaml':RAW},{'a.yaml':RAW,'a.py':'raise AssertionError'},
                    {'world.yaml':RAW+'rounds: 9','ui.yaml':'{}'},
                    {'a.yaml':RAW+'ui: {title: &x hi, intro: *x}'}]:
        path.write_bytes(archive(members))
        with pytest.raises(ValueError):
            load(path)


def test_save_slots_and_takeover(client):
    doc=RAW.replace('allow_saves: true','allow_saves: true, save_slots: 2, allow_takeover: true')
    assert upload(client,'signal_lab.yaml',doc).status_code==200
    sid=start(client)
    move(client,sid,'send')
    def save(n):
        return client.post('/api/seats/save',json={'session_id':sid,'slot':n})
    assert save(3).status_code==400
    assert save(2).status_code==200
    assert client.post('/api/seats/load',json={'template':'signal_lab'}).status_code==404
    seats={'0':'script','1':'human'}
    r=client.post('/api/seats/load',json=dict(template='signal_lab',slot=2,seats=seats))
    assert r.status_code==200,r.text
    assert r.json()['setup']['seats']==seats
    done=client.post('/api/seats/advance',json={'session_id':r.json()['session_id'],'actions':{'1':['idle']}})
    bundle=json.loads(done.text.strip().splitlines()[-1][6:])['bundle']
    assert bundle['actions'][0]==[0,0,['send']]


def test_minimal_cli_and_diagnostic(tmp_path):
    path=tmp_path/'solo.yaml'
    path.write_text('rounds: 1\nactors: {x: {budget: 0}}','utf8')
    def run():
        return subprocess.run([sys.executable,'-m','megumi_studio','smoke',str(path)],capture_output=True)
    proc=run()
    assert proc.returncode==0,proc.stdout
    assert json.loads(proc.stdout)['replay_verified']
    path.write_text('rounds: 1\nactors: {x: {budget: -1}}','utf8')
    proc=run()
    assert proc.returncode==1
    assert json.loads(proc.stdout)['fixes'][0]['field_path'].startswith('actors.x.budget')


def test_expanded_alphabet_matrix_and_script(tmp_path):
    path=tmp_path/'abc.yaml'
    path.write_text("""rounds: 2
signal_count: 3
actors:
  x: {budget: 2, policy: {'∅': {emit: 1}}}
  y: {budget: 1, policy: {'2': {emit: 1}}}
actions: [{id: emit, cost: [1,0], signal: 2}]
edges:
 - {source: x, target: y, detection: 1}
 - {source: y, target: x, detection: 1}
ui:
  tuning:
    controls:
      scale: {path: edges.0.noise_scale.0, label: scale, default: 1}
""",'utf8')
    s,b,ops,cfg=load(path,settings={'scale':1})
    assert len(b.meta['compiler'].matrices[0,1][0])==4
    g=Session(b,{i:ScriptSeat() for i in b.actors},99,ops)
    list(g.events(auto=True))
    assert g.line.history[0].event_observations[0,1,-1]==2
    assert g.line.history[1].actions[1]=='emit'
    assert history_fingerprint(g.line.history)==g.report('abc',cfg)['bundle']['fingerprint']

def test_public_identity_is_read_only_and_bounded(client,monkeypatch):
    monkeypatch.setenv("MEGUMI_SANDBOX_MODE","1")
    assert upload(client,'signal_lab.yaml',RAW).status_code==200
    r=client.post('/api/worlds/identity',json={'template':'signal_lab'})
    assert r.status_code==200 and set(r.json())=={'physics','identities'}
    assert client.post('/api/worlds/clone',json={}).status_code==403
