from fastapi.testclient import TestClient
import pytest
from megumi_studio.services.simulate import ROOT, load, simulate
from megumi_studio.server.app import app


@pytest.fixture(scope="module")
def club():
    return simulate(*load(ROOT/"saekano_shuraba"))


def test_landing_and_legacy(club):
    client = TestClient(app)
    assert client.get("/api/templates").json()[0]["name"] == "saekano_shuraba"
    assert client.post("/api/simulate",json={}).json()["ui"]["title"] == club.ui.title
    for name in ("hierarchy_report","megumi_prototype"):
        assert not load(ROOT/name)[1].theatre


def test_budget_and_reactions(club):
    s = club.topology
    for trace in club.sample_traces:
        old = None
        time, energy = s.actors["tomoya"].budget,s.actors["tomoya"].attention
        for row in trace:
            action = row.actions["tomoya"]
            time -= {"send":1,"check":2,"idle":0}[action]
            energy -= {"send":1,"check":3,"idle":0}[action]
            assert time == row.remaining["tomoya"] >= 0
            assert energy == row.attention["tomoya"] >= 0
            assert row.observations[6] in ("⊥","∅")
            if row.actions["bystander"]!="idle":
                assert old and old.observations[6]=="⊥"
            old = row


def test_blog_endpoints(club):
    # M3 stable actor CRN. Pre-M3 reference numbers are archived at studio-pre-m3.
    for levels in club.presets.values():
        assert levels["0"]["score"]!=levels["1"]["score"]
    v=club.presets["verification"]
    assert v["0"]["score"].mean==pytest.approx(.149169921875,abs=1e-6)
    assert v["1"]["score"].mean==pytest.approx(.0670166015625,abs=1e-6)
    opened=club.presets["visibility"]["1"]["score"]
    assert opened.mean==pytest.approx(.2100830078125,abs=1e-6)
    assert opened.cvar10==pytest.approx(-.4716796875,abs=1e-6)
    h=simulate(*load(ROOT/"hierarchy_report"))
    assert h.stats["alert"].mean==pytest.approx(.02500000)
    assert h.presets["audit"]["1"]["violation"].mean==pytest.approx(.091796875)


def test_custom_package_roundtrip(club):
    client=TestClient(app)
    ui=club.ui.model_copy(deep=True)
    ui.title="Independent"
    ui.theatre.lines["flip"]="?"
    body={"scenario":club.topology.model_dump_json(),"ui":ui.model_dump_json()}
    assert client.post("/api/validate",json=body).status_code==200
    assert client.post("/api/simulate",json=body).json()["ui"]["title"]=="Independent"
    ui.theatre.highlight="unknown"
    body["ui"]=ui.model_dump_json()
    assert client.post("/api/validate",json=body).status_code==422
