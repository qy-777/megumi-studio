"""Runtime conformance fixtures, independent of shipped content."""
import math

import pytest
import yaml
from tests.session_driver import make
from megumi.replay.bundle import history_fingerprint, replay_bundle, import_bundle
from megumi.policies.seats import HumanSeat
from megumi.runtime.session import Session
from megumi_studio.registry import load


def save(tmp_path, data):
    path=tmp_path/'probe.yaml'
    path.write_text(yaml.safe_dump(data,sort_keys=False),'utf8')
    return path


def assert_replay(env):
    h=replay_bundle(import_bundle(env.replay()),env.bindings,config_hash=env.digest)
    assert history_fingerprint(h)==history_fingerprint(env.game.line.history)
    return history_fingerprint(h)


def test_compact_millions_no_materialization(tmp_path):
    names=[f'a{i}' for i in range(30)]
    env=make(save(tmp_path,dict(rounds=1,actors={'x':dict(budget={'slot':10})},
        actions=[dict(id=k,cost={'slot':1},signal=1) for k in names],
        runtime={'compact_plans':True})),role='x')
    env.reset()
    assert env.legal_actions().count()==math.comb(40,10)
    assert env.next_actions(['a0']*9)==tuple(names)
    assert env.next_actions(['a0']*10)==()
    with pytest.raises(ValueError,match='outside legal'):
        env.step(['a1']*11)
    env.step(['a1']*10)
    assert len(env.game.line.history[0].events[0])==10
    assert_replay(env)


def test_plan_equivalence(tmp_path):
    worlds=[]
    for compact in (False,True):
        env=make(save(tmp_path,dict(rounds=1,actors={'x':dict(budget={'a':3,'b':2})},
            actions=[dict(id=k,cost={axis:1},signal=1) for k,axis in zip('uvw','aba')],
            runtime={'compact_plans':compact,'mutex':[['u','v']]})),role='x')
        env.reset()
        legal=env.legal_actions()
        assert len(legal)==len(set(legal))
        assert set(env.next_actions(['v']))=={'v','w'}
        env.step(['u','w','w'])
        if compact:
            for j,plan in enumerate(legal):
                assert legal.rank(plan)==j
        worlds.append((tuple(legal),assert_replay(env)))
    assert worlds[0]==worlds[1]

def fixture():
    return dict(rounds=5,actors={k:dict(budget=dict(time=6)) for k in ('a','b')},
        edges=[dict(source='a',target='b',detection=1)],runtime=dict(
            compact_plans=True,initial_state=dict(open_now=1,total=0),
            systems=dict(
                objectives={'a':['open_now','total'],'b':['open_now','total']},
                fields={'open_now':dict(kind='flag')},
                networks={'link':[dict(source='a',target='b',field='open_now')]},
                routes={'ask_here':dict(network='link',colocated=True)},
                estimates={'hint':dict(owner='b',source='a',prior=0,gain=.5,evidence={'1':1})}),
            memory_window=1),
        blueprint=dict(actions=dict(ask=dict(owners=['a'],cost={'time':1},
            variants=[dict(id='here',signal=1,audience=['b'],add={'total':1})])),
            space=dict(places=['east','west'],initial={'a':'east','b':'east'},
                       paths=[dict(id='walk',source='east',target='west',duration=2,cost={'time':1},signal=0)])))


def drive(game,actions):
    return list(game.events(actions=actions))


def test_private_transit_visibility_and_memory(tmp_path):
    s,b,ops,digest=load(save(tmp_path,fixture()))
    game=Session(b,{0:HumanSeat(),1:HumanSeat()},13)
    def turn(x,y):
        return drive(game,{0:x,1:y})
    def wait(actor):
        return drive(game,{} if not actor else {0:['idle']})[-1]['info']
    assert wait(0)['present']==['b']
    turn(['ask_here','ask_here'],['idle'])
    first=wait(1)
    assert first['estimates']=={'hint':.75} and 'total' not in first['visible']
    turn(['idle'],['idle'])
    assert wait(1)['estimates']=={'hint':0}
    turn(['idle'],['b_walk'])
    assert wait(0)['present']==[]
    row=drive(game,{0:['ask_here']})[-1]
    assert row['info']['labels']=={'loc_b':'in_transit'}
    assert ('b_walk',) not in row['legal']
    turn(['ask_here'],['idle'])
    view=wait(1)
    assert view['labels']['loc_b']=='west' and not view['observations']
    turn(['idle'],['idle'])
    assert game.state=='FINISHED'
    assert tuple(b.objective(game.line.history,0))==(1,3)
    bundle=game.report('probe',digest)['bundle']
    assert history_fingerprint(replay_bundle(import_bundle(bundle),b,config_hash=digest))==history_fingerprint(game.line.history)


@pytest.mark.parametrize('mode,expected',[('priority',(4,0)),('proportional',(2,2))])
def test_contest_per_instance_and_process(tmp_path,mode,expected):
    rows=[dict(actor=k,action='take',source='pool',target=k,amount=2,allocation=mode,
               priority=int(k=='a' and mode=='priority')) for k in 'ab']
    data=dict(rounds=3,actors={k:dict(budget=dict(slot=4)) for k in 'ab'},
        actions=[dict(id=k,cost={'slot':1}) for k in ['take','start','cancel']],
        runtime=dict(initial_state=dict(pool=4,a=0,b=0,timer=0,met=0),
            systems=dict(transfers=rows,processes=[dict(start='start',cancel='cancel',duration=2,
                         timer='timer',require={'pool':0},success={'met':1})])))
    _,b,_,_=load(save(tmp_path,data))
    for cancel in [False,True]:
        game=Session(b,{0:HumanSeat(),1:HumanSeat()},13)
        drive(game,{0:['take','take','start'],1:['take','take']})
        r=game.line.history[-1]
        assert len(r.effects[-1].entries)==5
        assert (r.world_state.state['a'],r.world_state.state['b'])==expected
        assert r.world_state.state['pool']==0
        drive(game,{0:['cancel'] if cancel else ['idle'],1:['idle']})
        drive(game,{0:['idle'],1:['idle']})
        assert game.line.world_state.state['met']==int(not cancel)


def test_link_noninterference(tmp_path):
    prompts=[]
    for open_now in [0,1]:
        data=fixture()
        data['runtime']['initial_state']['open_now']=open_now
        s,b,ops,c=load(save(tmp_path,data))
        game=Session(b,{0:HumanSeat(),1:HumanSeat()},77)
        prompts.append(drive(game,{})[-1])
        drive(game,{0:['ask_here'],1:['idle']})
        assert bool(game.line.history[0].info_sets[1].observations) is False
        assert bool(game.line.history[0].next_info_sets[1].observations)==bool(open_now)
    assert prompts[0]==prompts[1]

def test_worldcheck_real_case(tmp_path):
    from megumi_studio.tools.worldcheck import check
    path=save(tmp_path,fixture())
    case=dict(steps=[dict(legal={'a':['a_walk']},actions={'a':['ask_here','ask_here']},
                          state={'total':2},received={'b':[['a',1],['a',1]]})])
    result=check(path,case)
    assert result['verified'] and len(result['steps'])==5
    case['steps'][0]['state']['total']=1
    with pytest.raises(ValueError,match='steps.0.state.total'):
        check(path,case)


def test_joint_signal_and_shared_expression(tmp_path):
    data=dict(rounds=1,actors={k:dict(budget=dict(time=int(k=='a'))) for k in 'abc'},
        actions=[dict(id='act',cost=dict(time=1),signal=1)],noise=[.5,1,1],
        edges=[dict(source='a',target=k,detection=.5) for k in 'bc'],
        runtime=dict(systems=dict(discovery='common',shared_expression=['a'])))
    for mode in ['common','opposed']:
        data['runtime']['systems']['discovery']=mode
        _,b,_,_=load(save(tmp_path,data))
        found=set()
        for seed in range(12):
            g=Session(b,{i:HumanSeat() for i in b.actors},seed)
            drive(g,{0:['act'],1:['idle'],2:['idle']})
            r=g.line.history[0]
            v,w=r.observations[0,1],r.observations[0,2]
            if mode=='common':
                assert v==w
            else:
                assert (v=='∅')!=(w=='∅')
            found.add(v)
        assert '∅' in found and len(found)>1


def test_study_boundary_and_takeover():
    from fastapi.testclient import TestClient
    from megumi_studio.server.app import app
    client=TestClient(app)
    entry=next(x for x in client.get('/api/templates').json() if x['name']=='megumi_prototype')
    n=len(yaml.safe_load(entry['scenario'])['actors'])
    def call(method,**kw):
        return client.post('/api/seats/'+method,json=kw)
    def start(study):
        return call('start',template=entry['name'],study=study,seats={i:'script' for i in range(n)}).json()['session_id']
    assert call('inspect',session_id=start(False)).status_code==403
    sid=start(True)
    assert call('inspect',session_id=sid,step=1).status_code==400
    assert 'step_settled' in call('advance',session_id=sid).text
    snap=call('inspect',session_id=sid).json()
    assert snap['step']==1 and not snap['eligible_for_evaluation']
    before=call('inspect',session_id=sid,actor=0,step=0).json()
    assert before['step']==0 and not {'state','last','networks','fingerprint'}&before.keys()
    child=call('branch',session_id=sid,actor=0,step=0).json()['session_id']
    assert 'waiting' in call('advance',session_id=child).text
    assert 'step_settled' in call('advance',session_id=child,actions={0:['idle']}).text
    assert 'step_settled' in call('advance',session_id=child).text
    assert call('inspect',session_id=sid).json()==snap

def test_fractions_across_turns(tmp_path):
    data=dict(rounds=2,actors={'x':dict(budget={'work':.3})},
        actions=[dict(id='small',cost={'work':.1}),dict(id='big',cost={'work':.2})],
        runtime={'compact_plans':True})
    env=make(save(tmp_path,data),role='x')
    env.reset()
    assert ('small','big') in env.legal_actions()
    assert env.step('small')[0]['budget']==(.2,)
    env.step('big')
    assert env.game.line.budgets[0].values==(0.,)
    assert_replay(env)


def test_estimates_from_private_window_only(tmp_path):
    data=fixture()
    data['actors']['b']['reactions']=[dict(estimate_min={'hint':.4},choose={'b_walk':1})]
    for rate in [0,1]:
        data['edges'][0]['disclosure']=rate
        env=make(save(tmp_path,data),role='a')
        env.reset()
        env.step('ask_here')
        env.step('idle')
        assert env.game.line.history[1].actions[1]==('b_walk' if rate else 'idle')
    data['actors']['a']['reactions']=[dict(estimate_min={'hint':.4},choose={'idle':1})]
    with pytest.raises(ValueError,match='own estimate'):
        load(save(tmp_path,data))


def test_compact_and_exhaustive_crn_identical(tmp_path):
    from megumi.policies.seats import ScriptSeat
    for seed in [7,19,33,65]:
        runs=[]
        for compact in [False,True]:
            data=fixture()
            data['runtime'].update(compact_plans=compact,execution_noise=.82)
            s,b,ops,c=load(save(tmp_path,data))
            game=Session(b,{i:ScriptSeat(random=True) for i in b.actors},seed)
            list(game.events(auto=True))
            runs.append(history_fingerprint(game.line.history))
        assert runs[0]==runs[1]


def test_blueprint_lowered_equivalence(tmp_path):
    from megumi.schemas.structures import expand
    import zipfile
    data=fixture()
    path=save(tmp_path,data)
    folder=tmp_path/'folder'
    folder.mkdir()
    raw=yaml.safe_dump(expand(data),sort_keys=False)
    (folder/'world.yaml').write_text(raw,'utf8')
    archive=tmp_path/'demo.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('world.yaml',raw)
    hashes=[]
    for source in [path,folder,archive]:
        env=make(source,role='a')
        env.reset()
        for action in ('ask_here','a_walk','idle','idle','idle'):
            env.step(action)
        hashes.append((env.bindings.meta['physics_hash'],assert_replay(env)))
    assert len(set(hashes))==1

@pytest.mark.parametrize('detection,disclosure,window,allowed',[
    (0,1,1,False),(1,1,1,False),(1,0,1,True),(1,0,0,False)])
def test_menu_depends_on_delivered_evidence(tmp_path,detection,disclosure,window,allowed):
    data=fixture()
    data['actions']=[dict(id='respond',cost={'time':1})]
    data['runtime']['memory_window']=window
    data['runtime']['availability']={'respond':{'received':dict(sender='a',symbols=['⊥'],within=2)}}
    data['edges'][0].update(detection=detection,disclosure=disclosure)
    _,b,_,_=load(save(tmp_path,data))
    game=Session(b,{0:HumanSeat(),1:HumanSeat()},13)
    drive(game,{0:['ask_here'],1:['idle']})
    row=drive(game,{0:['idle']})[-1]
    assert (('respond',) in row['legal']) is allowed
    assert 'open_now' not in row['info']['visible']
