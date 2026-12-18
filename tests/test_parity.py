from megumi.policies.seats import HumanSeat, ScriptSeat
from megumi.runtime.session import Session
from tests.session_driver import make


def test_interactive_parity():
    from megumi_studio.server.app import _replay_context
    name='saekano_shuraba'
    ctx=_replay_context(world_id=name)
    s=ctx['s']
    role=next(iter(s.actors))
    sdk=make(name,role)
    sdk.reset(39)
    roster={i:ScriptSeat() for i in range(len(s.actors))}
    roster[0]=HumanSeat()
    interactive=Session(ctx['bindings'],roster,39,ctx['ops'])
    while sdk.legal_actions():
        ids=sdk.legal_actions()[0]
        sdk.step(ids)
        list(interactive.events({0:ids}))
    assert sdk.replay()['fingerprint']==interactive.report(name,ctx['config_hash'])['bundle']['fingerprint']
