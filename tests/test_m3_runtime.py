"""Cross-entry semantic checks with real coordinate streams and kernels."""
import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from megumi.policies.seats import ScriptSeat
from megumi.runtime.session import Session
from megumi.replay.bundle import history_fingerprint
from megumi_studio.registry import load
from megumi_studio.services.batch import World, DISPLAY
from megumi_studio.server.app import app


@pytest.mark.parametrize("name", ["saekano_shuraba", "hierarchy_report", "megumi_prototype"])
@pytest.mark.parametrize("audit", [0., 1.])
def test_accelerator_matches_every_event_and_budget(name, audit):
    s, b, ops, cfg = load(name, overrides={"audit": audit})
    preview = World(s, 20261215, 16)
    games = [Session(b, {i: ScriptSeat() for i in b.actors}, 20261215, ops, episode=k)
             for k in range(16)]
    for t in range(b.rounds):
        preview.advance(preview.decisions())
        for k, game in enumerate(games):
            list(game.events())
            rec = game.line.history[-1]
            assert [preview.ids[a] for a in preview.choice[k]] == list(rec.actions.values())
            assert [DISPLAY[v+1] for v in preview.obs[k]] == [
                rec.event_observations[i, j, -1] for i, j in b.pairs]
            for i in b.actors:
                actual = b.preference((rec,),i)
                assert preview.personal(i)[k] == pytest.approx(actual)
                assert rec.budgets[i].values == (preview.left[k,i], preview.energy[k,i])
                assert b.meta["compiler"].audit(rec.actions[i], i, t, game.line.rng) == (
                    preview.wrong[k,i], preview.alert[k,i])


def test_play_export_and_sdk_same_history():
    name = "saekano_shuraba"
    s, b, ops, cfg = load(name)
    game = Session(b, {i: ScriptSeat() for i in b.actors}, 7, ops)
    list(game.events(auto=True))
    expected = history_fingerprint(game.line.history)
    client = TestClient(app)
    req = dict(template=name, seed=7)
    exported = client.post("/api/replay/export", json=req).json()
    assert exported["fingerprint"] == expected
    assert exported["bundle"]["config_hash"] == cfg
    view = client.post("/api/play/start", json=dict(**req, human_role=next(iter(s.actors)))).json()
    ref = dict(session_id=view["session_id"])
    for step in game.line.history:
        view = client.post("/api/play/step", json=dict(**ref, action_id=step.actions[0])).json()
        assert "fingerprint" not in view
    assert client.post("/api/play/reveal", json=ref).json()["fingerprint"] == expected


def test_effective_identity_and_validation():
    assert load("hierarchy_report", overrides={"audit": 0})[-1] != load(
        "hierarchy_report", overrides={"audit": 1})[-1]
    client = TestClient(app)
    report = client.post("/api/lint", json={"template":"hierarchy_report"}).json()
    assert report["wiring"]["controls.audit"]["status"] == "ACTIVE"
    assert report["wiring"]["controls.friction"]["status"] == "INACTIVE"


def test_no_reverse_imports():
    import megumi
    root = Path(megumi.__file__).parent
    for package in ["runtime", "kernel", "schemas", "policies", "replay"]:
        assert (root/package).is_dir()
        for path in (root/package).glob("*.py"):
            banned = {"solvers","scenarios","core","experiments","server","fastapi","desktop"}
            banned.update({"benchmark", "megumi_studio", "megumi_benchmark"})
            for node in ast.walk(ast.parse(path.read_text("utf8"))):
                names = []
                if isinstance(node,ast.ImportFrom) and not node.level:
                    names = [node.module]
                elif isinstance(node,ast.Import):
                    names = [a.name for a in node.names]
                assert not {x.split(".")[0] for x in names} & banned, path

def test_delivery_and_actor_utility_differ_on_pre_channel_distortion():
    s, _, _, _ = load("megumi_prototype",overrides={"visibility":1,"audit":0})
    first = next(iter(s.actors.values()))
    first.distortion=1
    s.edges[0].detection=1
    s.noise=(1.,1.,1.)
    import numpy as np
    w=World(s,1,1)
    w.advance(np.full((1,len(s.actors)),w.direct))
    assert w.wrong[0,0] and w.obs[0,0] == 0 and w.value[0,0] == 1
    assert w.delivered(0)[0] == 0
    assert w.points(0)[0] == -s.false_cost
