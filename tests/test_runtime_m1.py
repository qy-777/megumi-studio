import asyncio
import json
import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from megumi.runtime.adapter import build_runtime
from megumi.runtime.session import Session
from megumi.policies.seats import LLMSeat, HumanSeat, ScriptSeat
from megumi.replay.bundle import import_bundle, replay_bundle, history_fingerprint
from megumi.kernel.sandbox import SandboxLimitError
from megumi_studio.server.app import app
from megumi_studio.server import worlds
from megumi.schemas import ScenarioTemplate
from megumi_studio.services.world import World


def scenario(**runtime):
    return ScenarioTemplate.model_validate(dict(rounds=2,focus=['a','b'],noise=[1,1,1],
        actors={k:dict(budget=5,send=1) for k in 'abc'},
        edges=[dict(source='a',target=k,detection=1) for k in 'bc'],
        controls=dict(visibility=1,verification=0,audit=0),runtime=runtime or None))


def test_shared_compiler_no_network():
    s=scenario()
    s.actors['a'].presence=.3
    s.edges[0].noise=(.2,None,.6)
    s.edges[1].disclosure=.25
    world=World(s,11)
    b,_=build_runtime(s)
    assert list(b.discovery.p.values())==list(world.detect)
    assert list(b.meta['compiler'].matrices.values())==world.layers
    game=Session(b,{i:ScriptSeat() for i in b.actors},11)
    list(game.events(auto=True))
    assert game.budget.calls==64
    assert game.line.history[-1].budgets[0].values==(3,4)


def test_private_noninterference_and_barrier():
    async def exercise(hidden):
        s=scenario(dialogue=True,observation=['resources','channel'])
        s.edges[0].disclosure=0
        b,_=build_runtime(s)
        requests=[]
        gate=asyncio.Event()
        async def handle(req):
            nonlocal gate
            prompt=json.loads(json.loads(req.content)['messages'][-1]['content'])
            private=prompt['private']
            requests.append((private['actor'],req.content))
            if len(requests)%2:
                gate=asyncio.Event()
                await asyncio.wait_for(gate.wait(),1)
            else:
                gate.set()
            return httpx.Response(200,json={'choices':[{'message':{'content':
                json.dumps(dict(actions=['idle'],thought='ok'))}}]})
        seats={i:LLMSeat(httpx.MockTransport(handle)) for i in [1,2]}
        game=Session(b,{0:HumanSeat(),**seats},99)
        for t in range(2):
            rows=[r async for r in game.stream({0:['send']},texts={0:hidden})]
            assert rows[-1]['event']=='step_settled'
        private=[p for i,p in requests if i==1]
        assert hidden.encode() not in private[1]
        assert hidden.encode() in [p for i,p in requests if i==2][1]
        p=json.loads(json.loads(private[1])['messages'][-1]['content'])['private']
        assert p['messages'][0]['symbol']=='⊥' and p['messages'][0]['text'] is None
        assert p['channel']['0:1']['in'][0]==[0,0,1] and p['budget']==[5,6]
        return private
    assert asyncio.run(exercise('hidden-one'))==asyncio.run(exercise('hidden-two'))


def test_groups_rules_and_v2():
    s=scenario(dialogue=True,parser='rules',rules={'hello':'send'},
               groups={'team':['a','b'],'other':['b','c']},channels={'send':['team']})
    b,_=build_runtime(s)
    assert 'send' not in b.meta['actor_spaces'][2]
    game=Session(b,{0:HumanSeat(),1:ScriptSeat(),2:ScriptSeat()},21)
    for _ in range(2):
        list(game.events({0:['idle']},texts={0:'hello'}))
    assert game.line.history[0].observations[0,1]==1
    assert game.line.history[0].observations[0,2]=='∅'
    report=game.report('sample','1'*32)
    assert report['bundle']['version']==2 and 'hello' not in str(report['bundle'])
    replay=replay_bundle(import_bundle(report['bundle']),b)
    assert history_fingerprint(replay)==history_fingerprint(game.line.history)
    with pytest.raises(ValueError):
        replay_bundle(import_bundle(dict(report['bundle'],fingerprint='0'*32)),b)


def test_model_parser_budget_and_sandbox(monkeypatch):
    s=scenario(dialogue=True,parser='model',calls=1)
    b,_=build_runtime(s)
    calls=[]
    def answer(req):
        calls.append(req)
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(
            dict(actions=['send'],rationale='reason',utterance='hello'))}}]})
    game=Session(b,{0:LLMSeat(httpx.MockTransport(answer)),1:ScriptSeat(),2:ScriptSeat()},1)
    list(game.events(credentials={0:{'model':'local'}},auto=True))
    assert len(calls)==1 and game.line.history[0].decision_meta[0]['parser_fallback']
    assert game.line.history[1].decision_meta[0]['fallback']
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    from megumi.policies.llm_bridge import decide_async
    with pytest.raises(SandboxLimitError):
        asyncio.run(decide_async({},[('idle',)],{},httpx.MockTransport(answer)))
    assert len(calls)==1


def test_tuning_and_continuation(tmp_path,monkeypatch):
    s=scenario(initial_state={'old':7},continuation={'old':'next'})
    folder=tmp_path/'tiny'
    folder.mkdir()
    (folder/'world.yaml').write_text(yaml.safe_dump(s.model_dump(mode='json')),encoding='utf8')
    (folder/'ui.yaml').write_text(yaml.safe_dump(dict(tuning={'controls':{
        'gain':dict(path='edges.0.noise_scale.1',label='gain',default=1)}})),encoding='utf8')
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    c=TestClient(app)
    setup=dict(template='tiny',settings=dict(gain=.5),seats={str(i):'script' for i in range(3)})
    for count in range(2):
        sid=c.post('/api/seats/start',json=setup).json()['session_id']
        rows=c.post('/api/seats/advance',json=dict(session_id=sid,command='auto')).text
        report=json.loads(rows.strip().splitlines()[-1][6:])
        assert report['bundle']['initial'].get('next')==(7 if count else None)
        imported=c.post('/api/replay/import',json={'bundle':report['bundle']}).json()
        assert imported['fingerprint']==report['bundle']['fingerprint']
        setup['previous']=sid



def test_pause_during_inference_and_atomic_commit():
    async def run():
        b,_=build_runtime(scenario())
        entered=asyncio.Event()
        async def slow(req):
            entered.set()
            await asyncio.Event().wait()
        game=Session(b,{0:LLMSeat(httpx.MockTransport(slow)),1:ScriptSeat(),2:ScriptSeat()},12)
        async def advance():
            return [r async for r in game.stream(auto=True)]
        task=asyncio.create_task(advance())
        await asyncio.wait_for(entered.wait(),2)
        game.control('pause')
        rows=await asyncio.wait_for(task,2)
        assert game.state=='PAUSED' and not game.line.history
        assert not any(r['event']=='seat_decided' for r in rows)
        game.control('abort')
        assert game.state=='ABORTED'
    asyncio.run(run())


def test_hook_projection_and_parser_replay(tmp_path,monkeypatch):
    folder=tmp_path/'private'
    folder.mkdir()
    s=scenario(dialogue=True,parser='hook',observation=['objective'])
    (folder/'world.yaml').write_text(yaml.safe_dump(s.model_dump(mode='json')),encoding='utf8')
    (folder/'hooks.py').write_text("""def parse_dialogue(intent,info,legal):
    return ['send'] if info['objective']==(5,) else ['idle']
def observe_objective(info,budget):
    return (budget.values[0],)
""")
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    client=TestClient(app)
    setup=dict(template='private',seats={'0':'human','1':'script','2':'script'})
    sid=client.post('/api/seats/start',json=setup).json()['session_id']
    for _ in range(2):
        data=client.post('/api/seats/advance',json=dict(session_id=sid,actions={'0':['idle']},
                         texts={'0':'x'}))
    report=json.loads(data.text.strip().splitlines()[-1][6:])
    assert [a for t,i,a in report['bundle']['actions'] if i==0]==[['send'],['idle']]
    (folder/'hooks.py').write_text('raise RuntimeError()')
    restored=client.post('/api/replay/import',json=dict(bundle=report['bundle']))
    assert restored.json()['fingerprint']==report['bundle']['fingerprint']
    monkeypatch.setenv('MEGUMI_SANDBOX_MODE','1')
    assert client.post('/api/seats/start',json=setup).status_code==403


def test_deterministic_vector_play_crosscheck():
    import numpy as np
    from megumi.kernel.kernel import terminal_preference
    s=scenario()
    s.edges[0].disclosure=0
    s.edges[1].noise=(0,1,1)
    b,_=build_runtime(s)
    game=Session(b,{i:HumanSeat() for i in b.actors},101)
    w=World(s,101)
    for t in range(2):
        w.decisions()
        w.advance(np.array([[w.ids.index('send')]*3]))
        list(game.events({i:['send'] for i in b.actors}))
        rec=game.line.history[-1]
        for i,n in enumerate(s.actors):
            assert rec.budgets[i].values==(w.left[0,i],w.energy[0,i])
            for src,value in w.inbox(i).items():
                assert rec.observations[w.names.index(src),i]==value
            assert terminal_preference(b,game.line.history,i)==w.personal(i)[0]


def test_minimal_world_and_tuning_rejection(tmp_path,monkeypatch):
    folder=tmp_path/'bare'
    folder.mkdir()
    s=scenario()
    (folder/'world.yaml').write_text(yaml.safe_dump(s.model_dump(mode='json',exclude_none=True)),encoding='utf8')
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    client=TestClient(app)
    setup=dict(template='bare',seats={'0':'script','1':'script','2':'script'})
    assert client.post('/api/seats/start',json=dict(setup,settings={'__class__':1})).status_code==400
    sid=client.post('/api/seats/start',json=setup).json()['session_id']
    rows=client.post('/api/seats/advance',json=dict(session_id=sid,command='auto'))
    assert json.loads(rows.text.strip().splitlines()[-1][6:])['messages']==[]
