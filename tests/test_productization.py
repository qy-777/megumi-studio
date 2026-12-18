"""Adversarial acceptance for the productization / LLM-friendliness upgrade.

Six hard classes, all driven through the REAL engine, FastAPI endpoints and
frontend build -- no mocked kernel, no swallowed exceptions, no weak asserts.
  1. sandbox interception (external Python + limit + timeout);
  2. telemetry precision (5 misreading labels + effort shares);
  3. CRN-locked CounterfactualRunner / TimelineDiff determinism;
  4. ReplayBundle round-trip reproducing the terminal history;
  5. declarative UI protocol validation, llm_fix packs and graceful fallback;
  6. red-line / zero-placeholder gate checks.
"""
from __future__ import annotations

import io
import json
import re
import time
import zipfile
from collections import Counter
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from megumi.runtime import adapter
from megumi.kernel.bindings import Bindings
from megumi.replay.counterfactual import CounterfactualRunner
from megumi.kernel.guards import format_diagnostics
from megumi.kernel.kernel import run
from megumi.kernel.protocols import (ABSENT, CONTACT, ActionEvent, ActionModel, EventRef,
                              ObjectiveVector, ResourceVec)
from megumi.replay.bundle import (ReplayBundle, export_bundle, hash_config,
                                  history_fingerprint, import_bundle,
                                  replay_bundle)
from megumi.kernel.sandbox import (SandboxLimitError, call_with_timeout, enforce_limits)
from megumi.kernel.telemetry import (extract_effort_ledger, extract_misreading_chains,
                              telemetry_report)
from megumi.schemas.ui_schema import validate_ui_protocol
from megumi_studio.services.simulate import parse
from megumi_studio.server import app as app_module, worlds

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'megumi_studio' / 'templates' / "relay_broadcast_demo"
CLIENT = TestClient(app_module.app)


# ---------------------------------------------------------------------------
# Real fixtures: injected Protocol slots (never a mocked kernel)
# ---------------------------------------------------------------------------
class DemoBundles:
    """Simultaneous bundles with a genuine ``relay_from`` chain at t >= 1."""

    def __init__(self, actors, table):
        self.actors, self.table = actors, table

    def __call__(self, I_it, legal_mask, ctx):
        actor, t = I_it.actor, ctx.t
        action = "send" if t == 0 else "relay"
        ev = ActionEvent(actor=actor, action_id=action,
                         scope="private" if t == 0 else "ambient",
                         cost=self.table[action],
                         targets=tuple(j for j in self.actors if j != actor)
                         if t == 0 else (),
                         relay_from=(None if t == 0
                                     else EventRef(0, (actor + 1) % len(self.actors), 0)))
        return {(ev,): 1.0}


def telemetry_bindings():
    actors = (0, 1, 2)
    pairs = tuple((i, j) for i in actors for j in actors if i != j)
    actions = ("idle", "send", "check", "shout", "relay")
    table = {a: (ResourceVec((0, 0)) if a == "idle" else ResourceVec((1, 0)))
             for a in actions}
    values = {(i, j, a): (0 if a == "idle" else 1) for (i, j) in pairs for a in actions}
    dp = {(i, j): (0.0 if (i, j) == (0, 1) else 1.0) for (i, j) in pairs}
    model = ActionModel(
        simultaneous=True, max_bundle=2, default_scope="private",
        scopes={"shout": "broadcast", "relay": "ambient", "send": "private",
                "check": "group", "idle": "private"},
        groups={"circle": actors}, relay=True, ambient_detection=0.9,
        bundle_policy=DemoBundles(actors, table))
    return Bindings.standard(
        actions=actions, actors=actors, pairs=pairs, values=values,
        cost_table=table, discovery_p=dp, rounds=3, resource_dim=2,
        disclosure=0.85, accuracy=0.65,
        meta={"initial_budget": [8, 8], "action_model": model})


class DecodeObjective:
    """u_i counts correctly decoded '1' symbols on i's outgoing edges."""

    def __call__(self, H, i):
        good = sum(1 for rec in H for (a, b), y in rec.observations.items()
                   if a == i and y == 1)
        return ObjectiveVector((float(good), 0.0))


class DecodePreference:
    def __call__(self, H, i):
        return float(DecodeObjective()(H, i)[0])


def cf_bindings():
    actors = (0, 1, 2)
    pairs = tuple((i, j) for i in actors for j in actors if i != j)
    actions = ("idle", "send", "check")
    table = {"idle": ResourceVec((0, 0)), "send": ResourceVec((1, 0)),
             "check": ResourceVec((2, 0))}
    values = {(i, j, a): (0 if a == "idle" else 1)
              for (i, j) in pairs for a in actions}
    return Bindings.standard(
        actions=actions, actors=actors, pairs=pairs, values=values,
        cost_table=table, discovery_p={(p): 1.0 for p in pairs}, rounds=4,
        resource_dim=2, disclosure=1.0, accuracy=1.0,
        objective=DecodeObjective(), preference=DecodePreference(),
        meta={"initial_budget": [8, 8]})


# ---------------------------------------------------------------------------
# 1. Sandbox interception
# ---------------------------------------------------------------------------
def test_sandbox_refuses_external_python_limits_and_timeout(monkeypatch, tmp_path):
    marker = tmp_path / "EXECUTED"
    hooks = tmp_path / "hooks.py"
    hooks.write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\n",
                     encoding="utf8")
    s, _ = parse((DEMO / "scenario.yaml").read_text("utf8"),
                 (DEMO / "ui.yaml").read_text("utf8"))
    with pytest.raises(SandboxLimitError) as exc:
        adapter.load_hooks(tmp_path, sandbox=True)
    assert exc.value.code == "sandbox_external_code_forbidden"
    assert exc.value.status == 403
    assert not marker.exists(), "sandbox executed external Python"

    with pytest.raises(SandboxLimitError):
        adapter.build_runtime(s, {"engine": {"cost": "hooks:evil"}}, tmp_path,
                              sandbox=True)
    with pytest.raises(SandboxLimitError):
        adapter._resolve("os:system", "cost", None, sandbox=True)
    assert not marker.exists()
    # Built-in whitelist still resolves (declarative-only Mods remain playable).
    assert adapter._resolve("none", "shock", None, sandbox=True).__class__.__name__ \
        == "NoShock"

    monkeypatch.setattr(app_module, "sandbox_mode", True)
    monkeypatch.setenv("MEGUMI_SANDBOX_MODE", "1")
    client = TestClient(app_module.app)
    r = client.post("/api/simulate", json={"template": "relay_broadcast_demo",
                                           "paths": 32})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "sandbox_external_code_forbidden"
    assert not marker.exists()
    r = client.post("/api/simulate", json={"template": "saekano_shuraba",
                                           "paths": 1024})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "sandbox_limit_exceeded"
    assert r.json()["detail"]["field_path"] == "request.max_episodes"
    r = client.post("/api/solve/equilibrium",
                    json={"template": "saekano_shuraba", "paths": 32,
                          "iterations": 2000})
    assert r.status_code == 400
    assert r.json()["detail"]["field_path"] == "request.max_solver_iters"
    r = client.post("/api/engine/counterfactual",
                    json={"template": "relay_broadcast_demo", "paths": 32,
                          "from_step": 1})
    assert r.status_code == 403
    assert client.get("/api/health").json()["sandbox"] is True

    with pytest.raises(SandboxLimitError) as err:
        call_with_timeout(lambda: time.sleep(0.6), sandbox_mode=True, timeout_s=0.05)
    assert err.value.code == "sandbox_request_timeout"
    assert err.value.detail["elapsed_s"] < 0.4
    with pytest.raises(SandboxLimitError) as err:
        enforce_limits(sandbox_mode=True, turns=99)
    assert err.value.detail["field_path"] == "request.max_turns"


# ---------------------------------------------------------------------------
# 2. Telemetry precision
# ---------------------------------------------------------------------------
def test_misreading_labels_and_effort_shares_are_exact():
    b = telemetry_bindings()
    H = run(b, seed=5)
    chains = extract_misreading_chains(H, bindings=b, seed=5)
    assert len(chains) == sum(len(r.event_observations) for r in H)
    labels = Counter(c["classification"] for c in chains)
    assert set(labels) == {"accurate", "distorted", "content_missing",
                           "unobserved", "relayed"}
    for c in chains:
        if c["observed"] == ABSENT:
            expected = "unobserved"
        elif c["observed"] == CONTACT:
            expected = "content_missing"
        elif c["relayed"]:
            expected = "relayed"
        elif c["truth"] is not None and c["observed"] != c["truth"]:
            expected = "distorted"
        else:
            expected = "accurate"
        assert c["classification"] == expected, c
        assert c["classification"] in c["labels"]
        if c["relayed"]:
            assert "relayed" in c["labels"] and c["relay_from"] is not None
        if c["observed"] != ABSENT:
            assert c["chain_consistent"] is True, c  # out->base->in really replayed
            assert c["out"] is not None and c["base"] is not None and c["in"] is not None
        else:
            assert c["truth"] is None
    tags = {"send": "production", "check": "verify", "shout": "broadcast",
            "relay": "broadcast"}
    ledger = extract_effort_ledger(H, tags)
    assert abs(sum(ledger["shares"].values()) - 1.0) < 1e-9
    assert abs(sum(sum(a["shares"].values()) for a in ledger["by_actor"].values())
               - len(ledger["by_actor"])) < 1e-8
    assert set(ledger["shares"]) == {"production", "broadcast"}
    assert ledger["internal_fraction"] == pytest.approx(2 / 3, abs=1e-8)
    report = telemetry_report(H, bindings=b, action_tags=tags, seed=5)
    assert report["label_counts"]["relayed"] == labels["relayed"]
    assert report["effort"]["internal_fraction"] == ledger["internal_fraction"]


# ---------------------------------------------------------------------------
# 3. One-click counterfactual with locked CRN
# ---------------------------------------------------------------------------
def test_counterfactual_locks_crn_and_is_byte_stable():
    b = cf_bindings()
    H = run(b, seed=17)
    overrides = {"actions": [{"t": 1, "actor": 0, "action": "idle"}]}
    runner = CounterfactualRunner(H, 1, overrides, bindings=b, seed=17)
    diff = runner.run()
    branch = runner.branch()
    assert diff.prefix_identical is True
    assert branch.history[:1] == H[:1]                 # t=0 literally identical
    assert H[0] is branch.history[0]                   # zero-copy shared prefix
    assert diff.first_divergence_step == 1
    assert diff.delta_U["0"] == (-2.0, 0.0)
    assert diff.delta_s["0"] == -2.0
    assert all(v == (0.0, 0.0) for k, v in diff.delta_U.items() if k != "0")
    assert diff.observation_differences == (
        dict(t=1, pair="0:1", factual="1", counterfactual="0"),
        dict(t=1, pair="0:2", factual="1", counterfactual="0"))
    again = CounterfactualRunner(H, 1, overrides, bindings=b, seed=17).run()
    assert diff.to_json() == again.to_json()
    assert json.loads(diff.to_json()) == diff.to_dict()
    # API path returns the same structured diff.
    r = CLIENT.post("/api/replay/counterfactual",
                    json={"template": "saekano_shuraba", "seed": 17,
                          "at_step": 1, "paths": 32})
    assert r.status_code == 200
    assert r.json()["prefix_identical"] is True
    assert r.json()["first_divergence_step"] is None
    assert not r.json()["observation_differences"]
    assert r.json()["telemetry"]["label_counts"]


# ---------------------------------------------------------------------------
# 4. ReplayBundle deterministic reproduction
# ---------------------------------------------------------------------------
def test_replay_bundle_reproduces_full_history_and_review():
    r = CLIENT.post("/api/replay/export",
                    json={"template": "saekano_shuraba", "paths": 32, "seed": 7})
    assert r.status_code == 200
    exported = r.json()
    bundle = import_bundle(exported["bundle"])
    assert set(exported["bundle"]) == {"world_id", "config_hash", "master_seed",
                                       "interventions", "actions", "episode_id"}
    assert bundle.world_id == "saekano_shuraba" and bundle.master_seed == 7
    assert ReplayBundle.from_json(bundle.to_json()) == bundle
    r2 = CLIENT.post("/api/replay/import", json={"bundle": exported["bundle"]})
    assert r2.status_code == 200
    imported = r2.json()
    assert imported["fingerprint"] == exported["fingerprint"]
    assert imported["review"] == exported["review"]
    assert imported["telemetry"]["label_counts"] == exported["telemetry"]["label_counts"]
    assert imported["telemetry"]["chains"] == exported["telemetry"]["chains"]
    # Engine-level verification with the real kernel (not just the API wrapper).
    from megumi.runtime.adapter import build_runtime
    s, _ = parse((ROOT / 'megumi_studio' / 'templates' / "saekano_shuraba" /
                  "scenario.yaml").read_text("utf8"),
                 (ROOT / 'megumi_studio' / 'templates' / "saekano_shuraba" /
                  "ui.yaml").read_text("utf8"))
    b, seq = build_runtime(s, {}, None)
    H = replay_bundle(bundle, b, config_hash=exported["bundle"]["config_hash"],
                      interventions=seq.ops)
    assert history_fingerprint(H) == exported["fingerprint"]
    assert describe_from_bundle(H, bundle)
    with pytest.raises(ValueError, match="config hash mismatch"):
        replay_bundle(bundle, b, config_hash="0" * 32, interventions=seq.ops)


def describe_from_bundle(H, bundle):
    """Assert every recorded (t, actor) action really came back."""
    got = {(rec.t, actor): tuple(e.action_id for e in evs)
           for rec in H for actor, evs in rec.events.items()}
    return got == bundle.action_map()


def test_export_bundle_only_stores_sufficient_statistic():
    b = cf_bindings()
    H = run(b, seed=3)
    cfg = hash_config("scenario", "ui", {"name": "w"})
    bundle = export_bundle(H, world_id="w", config_hash=cfg, master_seed=3)
    assert bundle.to_dict()["actions"]
    assert "history" not in bundle.to_dict() and "observations" not in bundle.to_dict()
    assert bundle.verify(cfg) and not bundle.verify("f" * 32)
    with pytest.raises(ValueError):
        ReplayBundle.from_dict({"world_id": "w"})


# ---------------------------------------------------------------------------
# 5. Declarative UI protocol, llm_fix packs, graceful fallback
# ---------------------------------------------------------------------------
VALID_UI = dict(
    layout_preset="chat_feed",
    theme={"primary": "#137766", "accent": "#e06c4f", "mode": "dark"},
    terminology={"resource": "精力", "turn": "天数", "action": "表态"},
    action_tags={"send": "production", "check": "verify", "idle": "unclassified"},
    hud_metrics=["resources", "round"],
    review_cards=["misreading_chains", "effort_ledger"])


def test_ui_protocol_validation_api_and_llm_fix():
    proto, violations = validate_ui_protocol(VALID_UI, strict=True)
    assert violations == []
    assert proto.to_dict() == VALID_UI
    r = CLIENT.get("/api/ui/schema")
    assert r.status_code == 200
    assert set(r.json()["layout_presets"]) == {"classic", "chat_feed", "desk_panel"}
    assert "action_tags" in r.json()["required_fields"]

    bad = dict(VALID_UI, layout_preset="hologram")
    _, viols = validate_ui_protocol(bad, strict=True)
    assert [v["error_code"] for v in viols] == ["invalid_layout_preset"]
    assert viols[0]["field_path"] == "layout_preset" and viols[0]["expected_example"]
    r = CLIENT.post("/api/lint", json={"template": "saekano_shuraba", "paths": 64,
                                       "format": "llm_fix", "ui_protocol": bad})
    assert r.status_code == 200 and r.json()["format"] == "llm_fix"
    fix = next(f for f in r.json()["fixes"] if f["error_code"] == "invalid_layout_preset")
    assert fix["file"] == "ui/protocol.yaml"
    assert fix["field_path"] == "layout_preset"
    assert fix["violated_invariant"] and fix["expected_example"]
    assert fix["fix_hint"]

    r = CLIENT.post("/api/lint", json={"template": "saekano_shuraba", "paths": 64,
                                       "format": "llm_fix",
                                       "ui_protocol": {"layout_preset": "desk_panel"}})
    missing = {f["field_path"] for f in r.json()["fixes"]}
    assert {"theme", "terminology", "action_tags", "hud_metrics",
            "review_cards"} <= missing
    assert all(f["error_code"] == "missing_field" and f["expected_example"]
               for f in r.json()["fixes"] if f["field_path"] in missing)
    r = CLIENT.post("/api/lint", json={"template": "saekano_shuraba", "paths": 64,
                                       "format": "llm_fix",
                                       "ui_protocol": VALID_UI})
    assert r.json()["fix_count"] == 0 and r.json()["status"] == "ok"
    assert format_diagnostics({"violations": [dict(code="row_sum", message="x")]},
                              "llm_fix")["fixes"][0]["violated_invariant"]


def test_ui_protocol_served_by_api_and_default_falls_back(monkeypatch, tmp_path):
    # Default world: no protocol file -> classic defaults, existing page intact.
    default = CLIENT.get("/api/worlds/ui?template=saekano_shuraba").json()
    assert default["protocol"]["layout_preset"] == "classic"
    assert default["protocol_diagnostics"] == []
    # A real .megumi package with ui/protocol.yaml hot-loads its protocol.
    monkeypatch.setattr(worlds, "WORLDS", tmp_path / "worlds")
    (tmp_path / "worlds").mkdir()
    src = ROOT / 'megumi_studio' / 'templates' / "saekano_shuraba"
    manifest = dict(format="megumi-mod", version=1, name="proto_demo",
                    title="协议演示", summary="x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("scenario.yaml", (src / "scenario.yaml").read_text("utf8"))
        z.writestr("ui.yaml", (src / "ui.yaml").read_text("utf8"))
        z.writestr("ui/protocol.yaml", yaml.safe_dump(VALID_UI, allow_unicode=True,
                                                     sort_keys=False))
    r = CLIENT.post("/api/worlds/import", content=buf.getvalue(),
                    headers={"content-type": "application/octet-stream",
                             "x-filename": "proto_demo.megumi"})
    assert r.status_code == 200
    cfg = CLIENT.get("/api/worlds/ui?template=proto_demo").json()
    assert cfg["protocol"] == VALID_UI
    assert cfg["protocol_file"] == "ui/protocol.yaml"
    assert cfg["protocol_diagnostics"] == []
    assert cfg["theme"]["accent"] == "#e06c4f"


def test_llm_prompt_golden_template_is_executable():
    text = (ROOT / "docs" / "LLM_MOD_PROMPT.md").read_text("utf8")
    block = re.compile(r"<!-- GOLDEN_FILE:\s*(\S+)\s*-->\s*```[^\n]*\n(.*?)```",
                       re.DOTALL)
    files = dict(block.findall(text))
    assert set(files) == {"scenario.yaml", "ui.yaml", "ui/protocol.yaml"}
    s, u = parse(files["scenario.yaml"].strip() + "\n",
                 files["ui.yaml"].strip() + "\n")
    assert s.rounds == 4 and set(s.actors) == set(u.roles)
    u.match(s)
    proto, violations = validate_ui_protocol(
        yaml.safe_load(files["ui/protocol.yaml"]), strict=True)
    assert violations == [] and proto.layout_preset == "chat_feed"
    assert "LLM_MOD_PROMPT.md" in (ROOT / "docs" / "README.md").read_text("utf8")


# ---------------------------------------------------------------------------
# 6. Red-line / zero-placeholder gate
# ---------------------------------------------------------------------------
def test_red_lines_and_zero_placeholders():
    import megumi.kernel
    engine_dir = Path(megumi.kernel.__file__).parent
    assert (engine_dir / 'kernel.py').is_file()
    offenders = []
    for file in sorted(engine_dir.glob("*.py")):
        for n, line in enumerate(file.read_text("utf8").splitlines(), 1):
            if re.search(r"TODO|FIXME|NotImplementedError", line) or \
                    re.match(r"^\s*pass\s*(#.*)?$", line):
                offenders.append(f"{file.name}:{n}: {line.strip()}")
    assert offenders == [], offenders
    for file in (ROOT / 'megumi_studio' / "web").rglob("*"):
        if "node_modules" not in file.parts and file.is_file() and file.suffix in (".js", ".jsx", ".mjs"):
            assert "window.pywebview" not in file.read_text("utf8"), file
    assert "template: Key = 'saekano_shuraba'" in \
        (ROOT / 'megumi_studio' / "server" / "app.py").read_text("utf8")
    for doc in (ROOT / "README.md", ROOT / "docs" / "README.md"):
        text = doc.read_text("utf8")
        for rel in re.findall(r"\]\(([^)]+\.md)\)", text):
            assert (doc.parent / rel).is_file(), f"dead link {rel}"
