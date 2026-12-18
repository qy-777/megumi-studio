import json
import time
import httpx
import pytest
from fastapi.testclient import TestClient
from megumi_studio.services.policies import RulePolicy,LLMPolicy,BestResponsePolicy
from megumi_studio.services.simulate import ROOT,load
from megumi_studio.server.app import app

client=TestClient(app)


def test_rules():
    p=RulePolicy({v:{a:1} for v,a in zip(('∅','⊥','0','1'),'abcd')})
    for v,k in zip(['∅','⊥',0,1],'abcd'):
        assert p.select_action({'sender':v},list('abcd'),{})==(k,None)
    assert p.select_action('⊥',['a'],{})==('a',None)


def test_llm(monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    def mock(req):
        prompt=json.loads(json.loads(req.content)['messages'][1]['content'])
        assert prompt['legal_actions']==['a','b'] and prompt['persona']=='editor'
        assert 'secrets' not in prompt
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"action_id":"b","thought":"Ready."}'}}]})
    def timeout(req):
        raise httpx.ReadTimeout('timeout')
    def invalid(req):
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"action_id":"x","thought":"!"}'}}]})
    for fn,key,expect in [(mock,'mock',('b','Ready.')),(timeout,'mock',('a',None)),
                          (invalid,'mock',('a',None)),(mock,None,('a',None))]:
        p=LLMPolicy(RulePolicy({}),api_key=key,transport=httpx.MockTransport(fn))
        assert p.select_action('∅',['a','b'],dict(persona='editor',secrets='hidden'))==expect
    monkeypatch.setenv('OPENAI_API_KEY','not-for-other-hosts')
    assert not LLMPolicy(RulePolicy({}),base_url='https://example.org/v1').key


@pytest.mark.parametrize('name',['saekano_shuraba','megumi_prototype','hierarchy_report'])
def test_play(name):
    s,u=load(ROOT/name)
    target=s.focus[0]
    params=dict(template=name,human_role=target,seed=123)
    opened=client.post('/api/play/start',json=params).json()
    sid={'session_id':opened['session_id']}
    assert opened['round']==1 and not opened['inbox']
    assert client.post('/api/play/reveal',json=sid).status_code==409
    assert client.post('/api/play/step',json=dict(**sid,action_id='missing')).status_code==422
    view=opened
    for t in range(s.rounds):
        assert not set(view)&{'thoughts','seed','truth','inboxes','policy','observations'}
        assert all(k in [e.source for e in s.edges if e.target==target] for k in view['inbox'])
        data=dict(**sid,round=t+1,action_id=view['legal_actions'][0])
        view=client.post('/api/play/step',json=data).json()
        assert client.post('/api/play/step',json=data).status_code==409
    assert view['done'] and not view['legal_actions']
    result=client.post('/api/play/reveal',json=sid).json()
    assert len(result['rounds'])==s.rounds
    assert result['rounds'][-1]['inboxes'][target]==view['inbox']
    assert client.post('/api/play/reveal',json=sid).json()==result
    response=client.post('/api/solve/best_response',json=dict(template=name,target_role=target,seed=123))
    assert response.json()==result['reference']


def test_search():
    s,_=load(ROOT/'saekano_shuraba')
    start=time.perf_counter()
    result=BestResponsePolicy.solve(s,s.focus[0])
    assert time.perf_counter()-start<1
    assert result['candidates']==81 and result['best']['mean']>result['current']['mean']
    assert set(result['improvement'])=={'mean','cvar10'}


def test_custom():
    s,u=load(ROOT/'megumi_prototype')
    world=s.model_dump()
    world.update(rounds=2,actions=[dict(id='go',cost=[1,1],verify=True,signal=1),
                                  dict(id='pause',cost=[0,0],signal=None)])
    for actor in world['actors'].values():
        actor.update(attention=1,policy={x:{'go':1} for x in ('∅','⊥','0','1')})
    u.actions={'go':'Go','pause':'Wait'}
    req=dict(scenario=json.dumps(world),ui=u.model_dump_json())
    b=client.post('/api/simulate',json=req).json()
    assert set(b['sample_traces'][0][0]['actions'].values())=={'go'}
    assert set(b['sample_traces'][0][1]['actions'].values())=={'pause'}
    sid=client.post('/api/play/start',json=dict(**req,human_role='A')).json()['session_id']
    first=client.post('/api/play/step',json=dict(session_id=sid,action_id='go')).json()
    assert first['legal_actions']==['pause']
    assert client.post('/api/play/step',json=dict(session_id=sid,action_id='go')).status_code==422
