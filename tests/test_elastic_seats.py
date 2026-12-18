import json
import pytest
import yaml
from fastapi.testclient import TestClient
from megumi_studio.server import worlds
from megumi_studio.server.app import app
from megumi_studio.registry import load
from megumi.runtime.session import Session
from megumi.policies.seats import ScriptSeat
from megumi.replay.bundle import import_bundle, replay_bundle
from megumi.schemas import UITemplate


@pytest.fixture
def world(tmp_path,monkeypatch):
    folder=tmp_path/'elastic'
    folder.mkdir()
    s=dict(rounds=2,actors={k:dict(budget=2,send=1) for k in ('a','b','c')},
           edges=[dict(source='a',target=k,detection=1) for k in ('b','c')],
           focus=['a','b'],noise=[1,1,1],controls=dict(visibility=1,verification=0,audit=0),
           runtime=dict(groups={'inner':['b']},channels={'check':['inner']},
                        phases=[dict(id='first',active=['b']),dict(id='last',active=['a','c'])]))
    dials=dict(roster=dict(kind='multi_select',label='席位',path='active_seats',options=['b'],default=1),
               mode=dict(kind='select',label='范围',options=['all','few'],default=0,
                         effects={'all':{},'few':{'edges.1.detection':.3,'controls.visibility':.2}}))
    for name,data in [('world',s),('ui',dict(tuning=dict(controls=dials)))]:
        (folder/(name+'.yaml')).write_text(yaml.safe_dump(data,sort_keys=False),encoding='utf8')
    monkeypatch.setattr(worlds,'WORLDS',tmp_path)
    return folder


def test_prune_before_play_and_replay(world):
    _,full,_,_=load(world)
    args=dict(roster=0,mode=1)
    s,b,ops,cfg=load(world,settings=args)
    assert b.meta['stable_ids']==full.meta['stable_ids'][::2]
    assert list(s.actors)==['a','c'] and s.focus is None
    assert len(s.edges)==1 and s.edges[0].detection==.3 and s.controls.visibility==.2
    assert s.runtime.groups['inner']==[] and not s.runtime.phases[0].active
    assert all('check' not in space for space in b.meta['actor_spaces'].values())
    game=Session(b,{i:ScriptSeat() for i in b.actors},42,ops)
    list(game.events(auto=True))
    assert game.line.t==4 and not game.line.history[0].active_actors
    report=game.report('elastic',cfg)['bundle']
    assert len(replay_bundle(import_bundle(report),b,config_hash=cfg))==4
    c=TestClient(app)
    setup=dict(template='elastic',seed=42,settings=args,seats={'0':'script','1':'script'})
    assert set(c.post('/api/seats/preview',json=setup).json()['stats'])=={'a','c'}
    sid=c.post('/api/seats/start',json=setup).json()['session_id']
    last=c.post('/api/seats/advance',json=dict(session_id=sid,command='auto')).text.strip().splitlines()[-1]
    assert json.loads(last[6:])['bundle']==report
    for value in (2,-1,.5):
        with pytest.raises(ValueError,match='invalid selection'):
            load(world,settings=dict(roster=value))


def test_effects_conflict_and_illegal_target(world):
    entry=worlds.read('elastic')
    ui=yaml.safe_load(entry['ui'])
    ui['tuning']['controls']['other']=dict(label='重复',path='controls.visibility',default=.3)
    from megumi.schemas import ScenarioTemplate
    with pytest.raises(ValueError,match='conflicting effects'):
        UITemplate.model_validate(ui).match(ScenarioTemplate.model_validate(yaml.safe_load(entry['scenario'])))
    ui['tuning']['controls']['mode']['effects']['all']['runtime.parser']=1
    with pytest.raises(ValueError,match='pattern'):
        UITemplate.model_validate(ui)
