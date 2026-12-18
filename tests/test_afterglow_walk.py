"""All eight positions use the same decision and settlement path."""
from megumi.runtime.session import Session
from megumi.policies.seats import HumanSeat
from megumi_studio.registry import load
from tests.test_single_mod import client
from tests.test_flagship import begin, advance


def test_all_seats_walk_work_and_return():
    world,b,ops,_=load("afterglow")
    ids=list(world.actors)
    assert len(ids)==8
    game=Session(b,{i:HumanSeat() for i in b.actors},20261215,ops)
    traces=[]
    for t in range(8):
        moves={}
        for i,k in enumerate(ids):
            start=k in {"tang","yan"}
            path=("idle","take","back","out","back","idle","cut","idle") if start else (
                "idle","out","take","back","idle","idle","cut","idle")
            moves[i]=[path[t]+"_"+k if path[t]!="idle" else "idle"]
        list(game.events(actions=moves))
        h=game.line.history[t]
        assert len(h.events)==8
        for i,k in enumerate(ids):
            event,=h.events[i]
            assert event.action_id==moves[i][0]
            if event.action_id.startswith(("out_","back_")):
                assert event.cost.values[0]==1 and event.cost.values[-1]==1
                assert h.world_state.state["loc_"+k]==int(event.action_id.startswith("out_"))
                traces.extend(y for (sender,receiver,j),y in h.event_observations.items()
                              if i==sender and j==event.event_idx and receiver!=sender)
    assert game.state=="FINISHED"
    assert "⊥" in traces and set(traces)<={"∅","⊥"}
    assert h.world_state.state["prints"]==h.world_state.state["proofs"]==8


def test_private_place_and_clock_gate_real_decisions(client):
    sid=begin(client)
    current=advance(client,sid)
    for t,a in enumerate(["credit","out_zhou","take_zhou","back_zhou","idle","idle","cut_zhou","idle"]):
        info=current["info"]
        assert current["event"]=="waiting" and info["turn"]==t
        assert [x for x in info["visible"] if x.startswith("loc_")]==["loc_zhou"]
        assert info["visible"]["loc_zhou"]==int(t in (2,3))
        assert ["out_zhou","build"] not in current["legal"]
        assert (["cut_zhou"] in current["legal"])==(t==6)
        assert (["take_zhou"] in current["legal"])==(t==2)
        if t in (2,3):
            assert ["build"] not in current["legal"] and ["out_zhou"] not in current["legal"]
        if t>0:
            assert ["credit"] not in current["legal"]
        assert [a] in current["legal"]
        current=advance(client,sid,{0:[a]},command="auto")
    assert len(current["bundle"]["actions"])==64
    assert current["state_values"]["final_zhou"]==1
