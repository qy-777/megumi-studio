import json
import httpx
import pytest
from fastapi.testclient import TestClient
from megumi.runtime import adapter
from megumi.kernel.sandbox import SandboxLimitError
from megumi.policies.seats import HumanSeat, SolverSeat, LLMSeat, ScriptSeat
from megumi.runtime.session import Session
from megumi.replay.bundle import replay_bundle, import_bundle, history_fingerprint
from megumi.kernel.telemetry import extract_misreading_chains
from megumi_studio.server.app import app, _replay_context

WORLD='saekano_shuraba'
KEY='sk-secret-test-999'


def test_mixed_private_retry(caplog):
    ctx=_replay_context(world_id=WORLD)
    b=ctx['bindings']
    requests=[]
    def reply(request):
        assert request.headers['authorization']=='Bearer '+KEY
        prompt=json.loads(json.loads(request.content)['messages'][0]['content'])
        requests.append(prompt)
        assert 'history' not in prompt['private']
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(
            dict(actions=['send','check']*20,rationale=KEY))}}]})
    seats={i:ScriptSeat() for i in b.actors}
    seats.update({0:HumanSeat(),1:SolverSeat('cfr',2),2:LLMSeat(httpx.MockTransport(reply))})
    game=Session(b,seats,42)
    for t in range(b.rounds):
        wait=list(game.events())[-1]
        assert game.state=='WAITING_HUMAN'
        rows=list(game.events({0:wait['legal'][0]},{2:dict(api_key=KEY)}))
        assert rows[-1]['event']=='step_settled'
        m=game.line.history[t].decision_meta[2]
        assert m['retry_count']==2 and m['fallback'] and m['rationale']
        with pytest.raises(TypeError):
            m['fallback']=False
        assert KEY not in str(rows)
    assert game.state=='FINISHED' and len(requests)==3*b.rounds
    assert requests[1]['repair']['field_path']=='actions'
    report=game.report(WORLD,ctx['config_hash'])
    assert KEY not in str(report)+str(game.line.history)+caplog.text
    restored=replay_bundle(import_bundle(report['bundle']),b,config_hash=ctx['config_hash'])
    assert history_fingerprint(restored)==history_fingerprint(game.line.history)
    assert extract_misreading_chains(restored)==report['telemetry']['chains']
    other=Session(b,seats,5)
    other.control('pause')
    assert other.state=='PAUSED'
    other.control('abort')
    assert other.state=='ABORTED'


def test_seat_stream_and_batch():
    client=TestClient(app)
    setup=dict(template=WORLD,seats={str(i):'random' for i in range(5)})
    sid=client.post('/api/seats/start',json=setup).json()['session_id']
    r=client.post('/api/seats/advance',json=dict(session_id=sid,command='auto'))
    rows=[json.loads(x[6:]) for x in r.text.splitlines() if x]
    assert rows[0]['event']=='seat_thinking' and rows[-2]['state']=='FINISHED'
    assert client.post('/api/replay/import',json={'bundle':rows[-1]['bundle']}).status_code==200
    fork=client.post('/api/replay/counterfactual',json=dict(bundle=rows[-1]['bundle'],at_step=0))
    assert fork.status_code==200 and fork.json()['first_divergence_step'] is None
    assert all(x==0 for x in fork.json()['delta_s'].values())
    stats=client.post('/api/seats/batch',json=dict(**setup,seeds=[2,3])).json()
    assert stats['episodes']==2 and len(stats['solver_delta'])==5


def test_replay_data_only(monkeypatch,tmp_path):
    c=TestClient(app)
    bundle=c.post('/api/replay/export',json=dict(template=WORLD)).json()['bundle']
    for change in [dict(world_id='../a'),dict(actions=[]),dict(config_hash='f'*32),
                   dict(interventions=[{'set':'policy','value':'invalid_module:bad'}])]:
        assert c.post('/api/replay/import',json={'bundle':{**bundle,**change}}).status_code in (400,403,422)
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    (tmp_path/'hooks.py').write_text('raise RuntimeError()')
    with pytest.raises(SandboxLimitError):
        adapter.load_hooks(tmp_path,sandbox=False)
    for path in ['simulate','engine/counterfactual','replay/counterfactual']:
        assert c.post('/api/'+path,json={'paths':65}).status_code==400
    assert c.post('/api/solve/best_response',json={'paths':65,'target_role':'tomoya'}).status_code==400

def test_world_without_labels(tmp_path,monkeypatch):
    from megumi_studio.server import worlds
    from megumi_studio.server.app import parse
    from megumi.schemas.ui_schema import DEFAULT_PROTOCOL
    (tmp_path/'world.yaml').write_text(worlds.read(WORLD)['scenario'], encoding='utf8')
    monkeypatch.setattr(worlds,'find',lambda name:(tmp_path,'mod'))
    for layout in ('classic','desk_panel'):
        if layout!='classic':
            (tmp_path/'ui.yaml').write_text(json.dumps(dict(DEFAULT_PROTOCOL,layout_preset=layout)))
        entry=worlds.read('example')
        parse(entry['scenario'],entry['ui'])
        assert worlds.ui_config('example')['protocol']['layout_preset']==layout


def test_kernel_deadline():
    from megumi.kernel.sandbox import deadline
    from megumi.kernel.kernel import run
    ctx=_replay_context(world_id=WORLD)
    token=deadline.set(0)
    try:
        with pytest.raises(SandboxLimitError,match='deadline'):
            run(ctx['bindings'],seed=5)
    finally:
        deadline.reset(token)

def test_llm_valid_and_secret_echo(caplog):
    from megumi.policies.llm_bridge import decide
    def response(request):
        assert request.headers['Authorization']=='Bearer '+KEY
        assert KEY not in request.content.decode()
        reason=KEY if request.url.host=='echo' else '等待'
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(
            dict(actions=['wait'],rationale=reason))}}]})
    for host in ['valid','echo']:
        action,meta=decide({},[('wait',)],dict(api_key=KEY,base_url='https://'+host),
                           httpx.MockTransport(response))
        assert action==('wait',) and meta['fallback']==(host=='echo')
        assert meta['retry_count']==(2 if host=='echo' else 0)
        assert KEY not in str(meta)+caplog.text

def test_public_world_blocks_script_and_undeclared_hooks(tmp_path,monkeypatch):
    from megumi_studio.server import worlds
    folder=tmp_path/'local'
    (folder/'ui').mkdir(parents=True)
    docs=worlds.read(WORLD)
    for key in ('scenario','ui'):
        (folder/(key+'.yaml')).write_text(docs[key],encoding='utf8')
    (folder/'ui'/'manifest.json').write_text('{"custom":true}')
    (folder/'ui'/'index.js').write_text('throw Error()')
    (folder/'hooks.py').write_text('raise RuntimeError()')
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    assert worlds.ui_config('local')['script'] is None
    r=TestClient(app).post('/api/simulate',json=dict(template='local',paths=12))
    assert r.status_code==403


def test_legacy_llm_secret_echo():
    from megumi_studio.services.policies import LLMPolicy,RulePolicy
    def echo(req):
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(
            dict(action_id='a',thought=KEY))}}]})
    p=LLMPolicy(RulePolicy({}),api_key=KEY,transport=httpx.MockTransport(echo))
    assert p.select_action('∅',['a'],{})==('a',None)
