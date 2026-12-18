"""Real waiting, settlement, transfer of provenance and deterministic playback."""
import json
import pytest

from megumi.replay.bundle import history_fingerprint, import_bundle, replay_bundle
from megumi_studio.registry import load
from megumi_studio.server.advisor import public_rules
from tests.test_single_mod import client
from tests.test_flagship import begin, advance


def test_rulebook_does_not_observe_initial_state_or_other_policy():
    s,b,_,_=load('afterglow')
    compiler=b.meta['compiler']
    before=public_rules(compiler,0,['build','pledge'])
    assert before['target']=='progress' and before['rates']['pledge']
    s.runtime.initial_state['signed']=1
    s.actors['tang'].persona='private marker'
    s.actors['tang'].policy.clear()
    assert public_rules(compiler,0,['build','pledge'])==before
    assert 'private marker' not in json.dumps(before)
    assert set(before)=={'target','quiet','rates','opponents','effects','gates'}


@pytest.mark.parametrize('world,n,opening',[
    ('afterglow',8,['pledge']), ('council_1627',9,['relief','fund'])])
def test_normal_and_delegated_same_physics(client,world,n,opening):
    def play(delegated):
        sid=begin(client,story=True,template=world,
                  seats={i:'script' if i else 'human' for i in range(n)})
        row=advance(client,sid)
        selected=next(a for a in row['legal'] if sorted(a)==sorted(opening))
        while row['event']=='waiting':
            assert 'audit' not in row and 'bundle' not in row
            assert row['public_rules']['target']
            turn=row['info']['turn']
            row=advance(client,sid,{0:selected if not turn else ['idle']},command='auto',
                        delegated={0:turn} if delegated and not turn else {})
        assert row['event']=='report'
        return row
    manual=play(False)
    result=play(True)
    bundle=result['bundle']
    assert bundle['delegated']==[[0,0]] and 'delegated' not in manual['bundle']
    assert [d['turn'] for d in result['decisions'] if d.get('delegated')]==[0]
    assert result['audit']==manual['audit']
    if n==8:
        item=next(x for x in result['audit']['delays'] if x['turn']==0)
        assert item==dict(turn=0,due=2,actions=['pledge'],fired=True,patch={'due':1},end={'due':0})
        assert result['state_values']['missed']==1
    else:
        assert sum(x['cost']['time'] for x in result['audit']['spending'] if x['actor']==0)==3
    _,b,ops,digest=load(world)
    h=replay_bundle(import_bundle(bundle),b,config_hash=digest,interventions=ops)
    assert history_fingerprint(h)==bundle['fingerprint']==manual['bundle']['fingerprint']
    for invalid in ([[123,0]],[[0,0],[0,0]],[[0,'private']]):
        with pytest.raises(ValueError):
            import_bundle(dict(bundle,delegated=invalid))


def test_stale_or_illegal_delegation_cannot_advance(client):
    sid=begin(client,story=True)
    advance(client,sid)
    for actions,tag in [(['build'],1),(['build','credit'],0)]:
        response=client.post('/api/seats/advance',json=dict(session_id=sid,actions={0:actions},delegated={0:tag}))
        assert '"event":"error"' in response.text
        row=advance(client,sid)
        assert row['event']=='waiting' and row['info']['turn']==0
