"""Adversarial class 8: executable documentation (anti doc-code drift).

Parses the fenced Hello Mod code blocks out of ``docs/MOD_DEV_GUIDE.md``,
materialises them on disk, then runs them through the REAL adapter, contract
guard and phase-barrier kernel. If the guide and the engine ever drift apart,
this test fails instead of quietly shipping a broken tutorial.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from megumi.runtime.adapter import build_runtime
from megumi.runtime.bridge import engine_contract
from megumi.kernel.guards import RuntimeGuard
from megumi.kernel.kernel import run
from megumi_studio.services.simulate import parse

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "MOD_DEV_GUIDE.md"
BLOCK = re.compile(r"<!-- HELLO_MOD_FILE:\s*(\S+)\s*-->\s*```[^\n]*\n(.*?)```",
                   re.DOTALL)


def _hello_files(tmp_path: Path):
    text = GUIDE.read_text("utf8")
    blocks = BLOCK.findall(text)
    assert blocks, "guide must contain machine-readable Hello Mod code blocks"
    folder = tmp_path / "hello_mod"
    folder.mkdir()
    for name, body in blocks:
        assert "/" not in name and "\\" not in name
        (folder / name).write_text(body.strip() + "\n", "utf8")
    return folder, dict(blocks)


def test_hello_mod_from_guide_passes_contract_and_three_steps(tmp_path):
    folder, blocks = _hello_files(tmp_path)
    assert {"scenario.yaml", "ui.yaml", "manifest.json"} <= set(blocks)
    s, u = parse((folder / "scenario.yaml").read_text("utf8"),
                 (folder / "ui.yaml").read_text("utf8"))
    manifest = json.loads((folder / "manifest.json").read_text("utf8"))
    assert manifest["name"] == "hello_mod"
    assert s.rounds == 3 and len(s.actors) == 2

    b, _ = build_runtime(s, manifest, folder)
    audit = engine_contract(s, manifest, folder, seed=20261215, steps=3)
    assert audit["status"] == "ok", audit["violations"]
    assert audit["violations"] == [] and audit["checks"]

    H = run(b, seed=20261215, guard=RuntimeGuard())
    assert len(H) == 3                       # exactly the 3 documented steps
    assert all(len(rec.events) == len(s.actors) for rec in H)
    assert all(rec.world_state.turn == rec.t + 1 for rec in H)
    assert all(rec.effects for rec in H)     # ResourceDelta from StandardResolver


def test_guide_field_dictionary_covers_declared_keys():
    """Every declarative knob actually parsed by the adapter appears in the guide."""
    text = GUIDE.read_text("utf8")
    for key in ("initial_budget", "simultaneous", "max_bundle", "default_scope",
                "scopes", "groups", "mutex", "ambient_detection", "relay",
                "receipt_visible", "bundle_policy", "active_actors", "feasible",
                "resolver", "visibility", "interventions"):
        assert f"`{key}`" in text, f"field dictionary is missing {key}"
    for scope in ("private", "group", "broadcast", "ambient"):
        assert f"`{scope}`" in text
    for effect in ("ResourceDelta", "StatePatch", "ScheduleEffect",
                   "AttachIntervention", "Terminate"):
        assert effect in text
    for code in ("bundle_over_budget", "mutex_conflict", "infeasible_action",
                 "row_sum", "info_inconsistency", "illegal_action_mass",
                 "resolution_error", "unknown_effect", "non_monotone_history"):
        assert code in text, f"troubleshooting table is missing {code}"


def test_doc_indexes_have_no_dead_links():
    for doc in (ROOT / "README.md", ROOT / "docs" / "README.md"):
        text = doc.read_text("utf8")
        assert "MOD_DEV_GUIDE.md" in text, f"{doc.name} must index the new guide"
        for rel in re.findall(r"\]\(([^)]+\.md)\)", text):
            assert (doc.parent / rel).is_file(), f"dead link in {doc.name}: {rel}"
    for rel in re.findall(r"\]\(([^)]+\.md)\)", GUIDE.read_text("utf8")):
        assert (GUIDE.parent / rel).is_file(), f"dead link in guide: {rel}"
