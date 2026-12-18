"""Real sessions through the public nine-seat authoring contract."""
import pytest
from megumi.kernel.sandbox import enforce_shape
from megumi.runtime.session import Session
from megumi.policies.seats import HumanSeat, ScriptSeat
from megumi.replay.bundle import history_fingerprint, import_bundle, replay_bundle
from megumi_studio.registry import load
from megumi.runtime.dialogue import player_view
from megumi.runtime.chain import Chain
from megumi_studio.server.advisor import review_facts
from tests.test_single_mod import client

WORLD = 'council_1627'
SEED = 20261215
E,S,C,H,G,D,L,Y,N = range(9)


@pytest.fixture(scope='module')
def compiled():
    return load(WORLD)


def game(compiled, seed=SEED, scripts=()):
    s,b,ops,_=compiled
    return Session(b,{i: ScriptSeat() if i in scripts else HumanSeat() for i in b.actors},seed,ops)


def step(g, plans=None):
    actions={i:(plans or {}).get(i,['idle']) for i in g.seats if isinstance(g.seats[i],HumanSeat)}
    list(g.events(actions=actions))
    return g.line.history[-1].world_state.state


def finish(g):
    while g.state!='FINISHED':
        step(g)
    return g.line.history[-1].world_state.state


def menu(g, who):
    rows=list(g.events(actions={i:['idle'] for i in range(who)}))
    row=rows[-1]
    assert row['event']=='waiting' and row['info']['actor']==who
    view=player_view(g.line.bindings,g.line.history,row['info'],g.rows)
    return view,{tuple(x) for x in row['legal']}


def observations(record,i,j):
    return [v for (sender,recipient,_),v in record.event_observations.items() if (i,j)==(sender,recipient)]


def test_location_deadline_and_same_inbox(compiled):
    s,b,_,_=compiled
    enforce_shape(s)
    assert (len(b.actors),s.rounds)==(9,12)
    g=game(compiled)
    info,now=menu(g,E)
    assert ('relief','fund') in now and ('audit_order',) not in now
    assert ('summon',) not in now and all('silver' not in x for x in info['visible'])
    assert all(not {'purge','retain'}<=set(row) for row in now)
    step(g,{E:['to_grand']})
    r=g.line.history[0]
    assert observations(r,E,C)==[7] and observations(r,E,D)==['⊥']
    assert not set(observations(r,E,N))-{'∅'}
    info,away=menu(g,E)
    assert info['visible']['loc_chongzhen']==1 and ('audit_order',) in away
    assert ('relief',) not in away and ('to_grand',) not in away
    assert ('to_palace',) in away
    step(g,{E:['to_palace']})
    for _ in range(9):
        step(g)
    _,last=menu(g,E)
    assert ('purge',) not in last and ('to_grand',) not in last
    a,b=game(compiled),game(compiled)
    step(a,{G:['bond']})
    step(b,{G:['bond'],H:['tax']})
    assert menu(a,E)==menu(b,E)
    pairs=[]
    for move in ('bond','parley'):
        m=game(compiled)
        step(m)
        step(m,{G:[move]})
        view,legal=menu(m,D)
        assert ('accuse',) in legal
        packet,=[e for e in view['events'] if e['sender']==G]
        assert packet['symbol']=='⊥' and packet['partner']=='cabinet'
        assert not {'text','action_id','truth','event_idx'}&packet.keys()
        pairs.append((view,legal))
    assert pairs[0]==pairs[1]


def test_random_environment_and_directed_lapse(compiled):
    s,b,ops,digest=compiled
    assert s.actors['heaven'].scoring_role=='environment'
    x,y=game(compiled,scripts=[N]),game(compiled,scripts=[N])
    while x.state!='FINISHED':
        step(x)
        step(y,{L:['false_report']})
    moves=[r.actions[N] for r in x.line.history]
    assert moves==[r.actions[N] for r in y.line.history]
    assert set(moves)<={'idle','raid','drought','plague','uprise'} and len(set(moves))>1
    assert sum(dict(idle=0,raid=1,drought=2,plague=1,uprise=2)[a] for a in moves)<=6
    other=game(compiled,seed=SEED+1,scripts=[N])
    finish(other)
    assert moves!=[r.actions[N] for r in other.line.history]
    g=game(compiled)
    _,sky=menu(g,N)
    assert all((move,) in sky for move in ('drought','plague','raid','uprise'))
    for _ in range(2):
        step(g,{N:['drought','raid','hex_guanning']})
    _,empty=menu(g,N)
    assert all(('hex_'+name,) in empty for name in list(s.actors)[:-1])
    assert all(not set(row)&{'drought','plague','raid','uprise'} for row in empty)
    for seat in list(s.actors)[:-1]:
        g=game(compiled)
        step(g,{N:['hex_'+seat]})
        state=g.line.history[-1].world_state.state
        assert [k for k,v in state.items() if k.startswith('slip_') and v]==['slip_'+seat]
        step(g)
        assert g.line.history[-1].world_state.state['slip_'+seat]==0
    g=game(compiled)
    step(g,{N:['hex_guanning']})
    info,legal=menu(g,G)
    clean=game(compiled)
    step(clean)
    assert legal==menu(clean,G)[1] and ('request',) in legal
    for action in ('request','fight','bond','vague'):
        ordinary,impaired=game(compiled),game(compiled)
        step(ordinary)
        step(impaired,{N:['hex_guanning']})
        step(ordinary,{G:[action]})
        step(impaired,{G:[action]})
        u,v=ordinary.line.history[-1],impaired.line.history[-1]
        assert u.actions[G]==v.actions[G]==action and u.budgets==v.budgets
        keys=[k for k in u.channel_trace if k[0]==G]
        assert keys and all(u.channel_trace[k][0]==v.channel_trace[k][0] for k in keys)
        assert any(u.channel_trace[k][1]!=v.channel_trace[k][1] for k in keys)
        assert u.discoveries==v.discoveries
        if action=='bond':
            assert observations(u,G,D)==observations(v,G,D)==['⊥']
    assert ('fight',) in legal and 'slip_guanning' in info['visible']
    step(g,{G:['request']})
    assert g.line.history[-1].world_state.state['urgent']==1
    assert menu(g,G)[0]['visible']['slip_guanning']==0
    finish(g)
    report=g.report(WORLD,digest)
    assert any(c['action']=='request' and c['truth']==2 and c['out']==11 for c in report['telemetry']['chains'])
    replay=replay_bundle(import_bundle(report['bundle']),b,config_hash=digest,interventions=ops)
    assert history_fingerprint(replay)==report['bundle']['fingerprint']


def test_arrears_retention_and_disrupted_dispatch(compiled):
    g=game(compiled)
    step(g,{E:['fund','purge'],H:['plead'],N:['raid']})
    step(g,{S:['pass_order'],H:['plead']})
    state=step(g)
    assert state['jam']==1 and state['authorized']==0 and state['mutiny']==1
    alt=game(compiled)
    step(alt,{E:['fund','retain'],H:['plead'],N:['raid']})
    step(alt,{S:['pass_order']})
    state=step(alt,{H:['remit']})
    assert state['authorized']==0 and state['silver']==5 and state['mutiny']==0
    assert state['party']>=2 and state['credit']<5


def test_delayed_crisis_and_counterfactual(compiled,client):
    _,b,ops,digest=compiled
    g=game(compiled)
    step(g,{E:['relief'],L:['skim'],N:['drought']})
    step(g,{G:['bond'],S:['polish'],D:['accuse']})
    step(g,{E:['summon'],D:['accuse']})
    step(g)
    step(g)
    end=finish(g)
    assert end['miscarriage']==end['arrested']==end['plunder']==1 and not end['truce']
    audit=review_facts(g.line)
    assert any(x['turn']==2 and x['due']==4 and x['fired'] and x['actions']==['summon'] for x in audit['delays'])
    bundle=g.report(WORLD,digest)['bundle']
    def branch(t,i,action):
        r=client.post('/api/replay/counterfactual',json=dict(bundle=bundle,at_step=t,
                      actions=[dict(t=t,actor=i,action=action)]))
        assert r.status_code==200,r.text[:150]
        return r.json()['state_values']
    relief=branch(1,L,'feed')
    assert relief['unrest']<end['unrest'] and not relief['plunder']
    pardon=branch(3,C,'mediate')
    assert not pardon['arrested'] and pardon['defense']>end['defense']
    assert history_fingerprint(g.line.history)==bundle['fingerprint']


def test_audience_freezes_parent_and_returns_once(compiled):
    _,b,ops,digest=compiled
    g=game(compiled)
    for _ in range(6):
        step(g)
    before=history_fingerprint(g.line.history)
    from megumi_studio.registry import folder_for
    flow=Chain.start(g,WORLD,digest,'audience',{i:HumanSeat() for i in range(3)},
                     target=folder_for('council_audience'))
    assert g.state=='SUSPENDED'
    step(flow.child,{1:['extract']})
    step(flow.child,{0:['send_trial']})
    assert g.line.t==6 and history_fingerprint(g.line.history)==before
    flow.finish()
    flow.finish()
    assert len(g.transfers)==1 and g.line.t==6
    assert step(g)['referral']==0
    assert step(g)['charges']==1
    finish(g)
    bundle=g.report(WORLD,digest)['bundle']
    assert bundle['version']==3
    replay=replay_bundle(import_bundle(bundle),b,config_hash=digest,interventions=ops)
    assert history_fingerprint(replay)==bundle['fingerprint']


def test_distortion_is_recorded_only_after_reveal(compiled):
    g=game(compiled)
    step(g,{H:['plead'],G:['request'],S:['present'],L:['truth']})
    private,_=menu(g,E)
    event,=[e for e in private['events'] if e['sender']==S]
    assert event['symbol']==10
    assert not {'truth','base','action_id','out'}&event.keys()
    finish(g)
    report=g.report(WORLD,compiled[-1])
    packet,=[c for c in report['telemetry']['chains']
             if c['t']==0 and c['actor']==S and c['receiver']==E]
    assert packet['classification']=='distorted'
    assert [packet[k] for k in ('truth','out','base','in','observed')]==[1,1,10,10,10]


def test_signal_mediated_reactions_and_no_secret_trial_switch(compiled):
    def play(action):
        g=game(compiled,scripts=[S,E])
        step(g,{G:[action]})
        step(g)
        step(g)
        return g.line.history
    plain,vague=play('request'),play('vague')
    assert observations(plain[0],G,S)==[2] and observations(vague[0],G,S)==[11]
    assert plain[1].actions[S]=='present' and vague[1].actions[S]=='hold'
    assert observations(plain[1],S,E)==[1] and observations(vague[1],S,E)==[12]
    assert plain[2].actions[E]=='fund' and vague[2].actions[E]=='to_grand'
    # Secretariat can distort its report without announcing the fact via a button.
    a,b=game(compiled),game(compiled)
    for x in (a,b):
        step(x)
    step(a,{S:['polish']})
    step(b)
    assert a.line.history[1].world_state.state['casefile']==1
    assert menu(a,E)[1]==menu(b,E)[1]


def test_fiscal_window_and_defense(compiled):
    # Three full remittances would leave one unit. At one unit only half-pay is legal.
    g=game(compiled)
    for _ in range(3):
        step(g,{E:['fund'],H:['plead']})
        step(g,{S:['pass_order'],H:['plead']})
        step(g,{H:['remit']})
    step(g,{E:['fund']})
    step(g,{S:['pass_order']})
    info,plans=menu(g,H)
    assert info['visible']['silver']==1 and ('remit',) not in plans and ('advance_pay',) in plans
    assert step(g,{H:['advance_pay']})['silver']==0
    # A timely, costly defense can avert a wrongful dismissal.
    x=game(compiled)
    step(x)
    step(x,{S:['polish'],D:['accuse']})
    step(x,{E:['summon']})
    step(x,{G:['defend']})
    assert not step(x)['arrested']


def test_private_meetings_need_visible_peer_without_witnesses(compiled):
    g=game(compiled)
    assert menu(g,E)[0]['present']==['silijian']
    step(g,{E:['to_grand']})
    info,options=menu(g,C)
    assert set(info['present'])=={'chongzhen','donglin'}
    assert ('endorse',) not in options
    assert {'action':'endorse','missing':[]} in info['blocked_meetings']
    g=game(compiled)
    step(g,{E:['to_grand'],D:['to_tea']})
    info,options=menu(g,C)
    assert info['present']==['chongzhen'] and ('endorse',) in options
    alone=game(compiled)
    step(alone,{S:['incognito']})
    info,options=menu(alone,S)
    assert info['present']==[] and ('tip',) not in options
    assert {'action':'tip','missing':['donglin']} in info['blocked_meetings']
    both=game(compiled)
    step(both,{S:['incognito'],D:['to_tea']})
    assert ('tip',) in menu(both,S)[1]


def test_request_uses_later_received_symbols_and_audit_closes(compiled):
    for reply in ('present','abridge','idle'):
        g=game(compiled)
        step(g,{E:['demand'],S:['present']})
        info,options=menu(g,E)
        assert info['requests'][0]['status']=='waiting' and ('demand',) not in options
        step(g,{S:[reply]})
        heard=observations(g.line.history[-1],S,E)
        item=menu(g,E)[0]['requests'][0]
        assert item['status']==('answered' if 1 in heard else 'expired')
        assert ('received' in item)==any(v in (1,8,12) for v in heard)
        if reply=='present':
            assert item['status']=='answered'
    g=game(compiled)
    step(g,{E:['to_grand']})
    step(g,{E:['audit_order']})
    assert ('audit_order',) not in menu(g,E)[1]


def test_distinct_evidence_before_countersignature():
    compiled=load('council_audience')
    for both in (True,False):
        g=game(compiled)
        info,options=menu(g,E)
        assert ('inspect',) in options and ('match',) not in options
        step(g,{E:['inspect'],S:['original'],2:['receipt' if both else 'silence']})
        info,options=menu(g,E)
        assert (('match',) in options)==both
        assert ('send_trial',) in options
        assert ('original',) not in menu(g,S)[1]
