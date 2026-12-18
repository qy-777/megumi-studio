"""Flagship contract checks on the real kernel, HTTP entry and replay."""
import json
import pytest
from tests.test_single_mod import client
from megumi_studio.registry import load
from megumi.runtime.session import scripted_history
from megumi.kernel.sandbox import enforce_shape, SandboxLimitError


def begin(client, role=0, **kw):
    args = dict(template="afterglow", seats={i: "human" if i==role else "script" for i in range(8)})
    result=client.post("/api/seats/start",json={**args,**kw})
    assert result.status_code==200, result.text
    return result.json()["session_id"]


def advance(client,sid,actions=None,**kw):
    r=client.post("/api/seats/advance",json=dict(session_id=sid,actions=actions or {},**kw))
    assert r.status_code==200, r.text[:200]
    rows=[json.loads(x[6:]) for x in r.text.splitlines() if x]
    assert all(x["event"] not in {"error","seat_decided"} for x in rows), rows[-1]["event"]
    return rows[-1]


def test_stage_private_trace_and_dense_bounds():
    s,b,ops,_=load("afterglow")
    assert len(s.edges)==56
    enforce_shape(s)
    with pytest.raises(SandboxLimitError):
        enforce_shape(s.model_copy(update={"rounds":10}))
    h=scripted_history(b,seed=20261215)
    assert len(h)==8
    seen=[]
    for step in h:
        for (sender,receiver,idx),y in step.event_observations.items():
            ev=next(a for a in step.events[sender] if a.event_idx==idx)
            if ev.action_id=="offer":
                assert receiver in (0,2,6,7)
                if receiver!=2:
                    assert y in ("∅","⊥")
                    seen.append(y)
    assert "⊥" in seen


def test_stage_due_and_controlled_branch(client):
    sid=begin(client)
    r=advance(client,sid)
    for i,action in enumerate(["pledge","build","build","build","explain","idle","build","idle"]):
        assert r["event"]=="waiting" and [action] in r["legal"]
        assert r["info"]["budget"][-1]==1
        assert "state_values" not in r["info"]
        if i:
            assert ["pledge"] not in r["legal"]
        r=advance(client,sid,{0:[action]},command="auto",beliefs={0:{"deal":.5}})
    assert r["state_values"]["missed"]==1
    assert r["bundle"]["analysis"][0][2]["deal"]==["brier",.5,.25]
    response=client.post("/api/replay/counterfactual",json=dict(bundle=r["bundle"],at_step=1,
        actions=[dict(actor=0,t=1,action="credit")]))
    assert response.status_code==200,response.text[:200]
    assert response.json()["state_values"]["missed"]==0
    assert response.json()["state_values"]["credit"]==1
    assert r["state_values"]["credit"]==0
    rewound=client.post("/api/seats/rewind",json=dict(session_id=sid,step=1))
    assert rewound.status_code==200,rewound.text
    new=rewound.json()["session_id"]
    turn=advance(client,new)
    assert turn["info"]["turn"]==1 and ["pledge"] not in turn["legal"]
    for action in ["credit","build","build","explain","idle","build","idle"]:
        turn=advance(client,new,{0:[action]},command="auto")
    assert turn["state_values"]["missed"]==0
    assert turn["bundle"]["actions"][:8]==r["bundle"]["actions"][:8]


def test_stage_takeover_one_use_and_art_isolation(client,tmp_path,monkeypatch):
    monkeypatch.setenv("MEGUMI_HOME",str(tmp_path))
    local=tmp_path/"portraits"/"afterglow"
    local.mkdir(parents=True)
    (local/"test.png").write_bytes(b"local")
    assert client.get("/api/stage/afterglow/test.png").content==b"local"
    monkeypatch.setenv("MEGUMI_SANDBOX_MODE","1")
    assert client.get("/api/stage/afterglow/test.png").status_code==404
    assert client.get("/api/stage/afterglow").json()["folder"] is None
    sid=begin(client,role=3)
    assert advance(client,sid,{3:["write"]})["state"]=="PAUSED"
    link=client.post("/api/seats/invite",json=dict(session_id=sid)).json()
    assert set(link)=={"token","step"}
    payload=dict(token=link["token"],template="afterglow")
    taken=client.post("/api/seats/accept",json=payload)
    assert taken.status_code==200,taken.text
    assert client.post("/api/seats/accept",json=payload).status_code==404
    assert advance(client,taken.json()["session_id"])==advance(client,sid)


def test_stage_child_window_and_v3(client):
    sid=begin(client)
    data=dict(parent_id=sid,template="nightcall",link_id="stairs",seats={0:"human",1:"script",2:"script"})
    for i in range(4):
        if i==2:
            assert client.post("/api/seats/start",json=data).status_code==400
        assert advance(client,sid,{0:["idle"]})["turn"]==i+1
    sub=begin(client,**data)
    for _ in range(3):
        result=advance(client,sub,{0:["decline"]})
    assert result["state_values"]["deal"]==0
    assert client.post("/api/seats/return",json=dict(session_id=sub)).json()["next_step"]==4
    assert client.post("/api/seats/start",json=data).status_code==400
    for _ in range(4):
        r=advance(client,sid,{0:["idle"]})
    assert r["bundle"]["version"]==3
    assert r["bundle"]["transfers"][0]["patch"]=={"signed":0}
    response=client.post("/api/replay/import",json=dict(bundle=r["bundle"]))
    assert response.status_code==200,response.text[:200]


def test_credit_is_one_shot_visible_and_enforced_by_server(client):
    sid=begin(client)
    first=advance(client,sid)
    assert ['credit'] in first['legal'] and ['pledge'] in first['legal']
    assert 'signed' not in first['info']['visible']
    second=advance(client,sid,{0:['credit']},command='auto')
    assert second['info']['previous']==['credit']
    assert second['info']['visible']['credit']==1
    assert ['credit'] not in second['legal'] and ['pledge'] not in second['legal']
    for stale in ('credit','pledge'):
        rejected=client.post('/api/seats/advance',json=dict(session_id=sid,actions={0:[stale]}))
        assert '"event":"error"' in rejected.text
    assert advance(client,sid)==second
    for _ in range(7):
        r=advance(client,sid,{0:['idle']},command='auto')
    assert r['state_values']['credit']==1 and r['state_values']['missed']==0
    options=next(d['alternatives'] for d in r['decisions'] if d['actor']==0 and d['turn']==1)
    assert 'credit' not in options and 'pledge' not in options
    assert client.post('/api/replay/import',json={'bundle':r['bundle']}).status_code==200


def test_stage_gates_do_not_leak_contract_or_allow_empty_promises(client):
    from megumi.schemas import ScenarioTemplate
    s,*_=load('afterglow')
    doc=s.model_dump()
    doc['runtime']['availability']['credit']['below']['signed']=1
    with pytest.raises(ValueError,match='hidden field'):
        ScenarioTemplate.model_validate(doc)
    sid=begin(client,role=2)
    r=advance(client,sid)
    assert ['sign'] not in r['legal'] and r['info']['visible']['terms']==0 and 'offer' not in r['info']['visible']
    sid=begin(client)
    for _ in range(6):
        r=advance(client,sid,{0:['idle']},command='auto')
    assert ['credit'] in r['legal'] and ['pledge'] not in r['legal']


def test_stage_disclosure_does_not_change_own_feedback(client):
    sid=begin(client)
    r=advance(client,sid,{0:['pledge']},command='auto')
    assert r['info']['previous']==['pledge']
    assert r['info']['visible']['credit']==0 and r['info']['visible']['promised']==1
    assert ['credit'] in r['legal'] and ['pledge'] not in r['legal']
    r=advance(client,sid,{0:['credit']},command='auto')
    assert r['info']['visible']['credit']==1
    assert r['info']['visible']['missed']==0
    assert all(len(row)==3 for row in r['info']['observations'])
    assert 'signed' not in r['info']['visible'] and 'offer' not in r['info']['visible']


def test_visible_envelopes_distinguish_glimpse_group_and_private_inbox(client):
    sid=begin(client,seed=20261215)
    r=advance(client,sid,{0:['credit']},command='auto')
    info=r['info']
    records={sender:(symbol,env) for (_,sender,symbol),env in
             zip(info['observations'],info['routes'],strict=True)}
    assert records[4]==('⊥',dict(route='hall',witness=True,partner='tang'))
    assert records[3]==('⊥',dict(route='art',witness=False))
    assert records[5]==(3,dict(route='all',witness=False))
    assert 1 not in records
    assert 'offer' not in json.dumps(info) and 'signed' not in json.dumps(info)
    sid=begin(client,role=1,seats={str(i):'human' for i in range(8)})
    inputs={i:['idle'] for i in range(8)}
    inputs[0]=['pledge']
    advance(client,sid,inputs)
    recipient=advance(client,sid,{0:['idle']})['info']
    assert recipient['actor']==1 and recipient['routes']==[dict(route='direct',witness=False)]
    outsider=advance(client,sid,{1:['idle']})['info']
    assert outsider['actor']==2 and outsider['routes']==[] and outsider['observations']==[]


def test_stage_response_is_delayed_and_based_on_visible_credit():
    from megumi.runtime.session import Session
    from megumi.policies.seats import HumanSeat, ScriptSeat
    _,bindings,ops,_=load('afterglow')
    def two_steps(first):
        game=Session(bindings,{i:ScriptSeat() if i else HumanSeat() for i in range(8)},20261215,ops)
        for action in (first,'build'):
            list(game.events(actions={0:[action]},auto=True))
        return [[row.events[i][0].action_id for i in (1,3)] for row in game.line.history]
    done=two_steps('credit')
    promised=two_steps('pledge')
    assert done[0]==promised[0]
    assert done[1]==['mix','write']
    assert promised[1]==['ask','argue']


def test_stage_visibility_changes_what_can_be_narrated():
    from megumi.runtime.session import Session
    from megumi.policies.seats import HumanSeat, ScriptSeat

    def inbox(**settings):
        _,b,ops,_=load("afterglow",settings=settings)
        game=Session(b,{i:ScriptSeat() if i else HumanSeat() for i in range(8)},20261215,ops)
        info=list(game.events(actions={0:['credit']},auto=True))[-1]['info']
        assert info['visible']['credit']==1
        return info['observations'],info['routes']

    ordinary,routes=inbox()
    concealed,still_visible=inbox(vision=0)
    assert routes==still_visible and len(routes)==6
    assert sum(y=='⊥' for _,_,y in ordinary)==2
    assert tuple(concealed)==tuple((t,i,'⊥') for t,i,_ in ordinary)
    absent,no_routes=inbox(reach=0)
    assert not absent and not no_routes


def test_continuous_scene_locks_identity_and_keeps_deal_off_wire(client):
    sid=begin(client,story=True)
    for _ in range(4):
        paused=advance(client,sid,{0:['idle']})
    assert paused['frame']['actor']==0 and paused['frame']['turn']==4
    assert 'signed' not in paused['frame']['visible']
    target=dict(parent_id=sid,template='nightcall',link_id='stairs',story=True,
                seats={0:'human',1:'script',2:'script'})
    assert client.post('/api/seats/start',json=target).status_code==400
    target['seats']={0:'script',1:'script',2:'human'}
    target['story']=False
    assert client.post('/api/seats/start',json=target).status_code==400
    target['story']=True
    sub=begin(client,**target)
    reply=advance(client,sub)
    for action in ('talk','retain','letGo'):
        assert reply['info']['actor']==2 and [action] in reply['legal']
        reply=advance(client,sub,{2:[action]},command='auto')
    assert set(reply)=={'event','state','turn','frame'} and reply['state']=='FINISHED'
    assert reply['frame']['actor']==2 and 'deal' not in reply['frame']['visible']
    response=client.post('/api/seats/return',json={'session_id':sub})
    assert response.status_code==200 and response.json()['next_step']==4
    info=advance(client,sid)['info']
    assert info['actor']==0 and info['turn']==4 and 'signed' not in info['visible']


def test_private_story_choices_are_routed_and_one_time(client):
    sid=begin(client,seats={i:'human' for i in range(8)})
    actions={i:['idle'] for i in range(8)}
    assert ['screen'] not in advance(client,sid)['legal']
    advance(client,sid,{**actions,0:['explain']})
    assert ['explain'] not in advance(client,sid)['legal']
    other=advance(client,sid,{0:['credit']})['info']
    assert other['actor']==1 and other['observations']==[]
    receiver=advance(client,sid,{1:['idle']})['info']
    assert receiver['actor']==2 and receiver['routes']==[{'route':'direct','witness':False}]
    advance(client,sid,{i:['idle'] for i in range(2,8)})
    assert ['screen'] in advance(client,sid)['legal']
    advance(client,sid,{**actions,0:['screen'],1:['mix']})
    r=advance(client,sid)
    assert ['screen'] not in r['legal'] and r['info']['visible']['progress']==2
