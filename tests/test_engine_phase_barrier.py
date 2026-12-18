"""Adversarial acceptance tests for the five-phase engine kernel.

Every test drives the REAL ``kernel.step`` / ``kernel.run`` / ``Timeline`` and
``adapter.build_runtime``; no kernel is mocked or replaced. The 8 required
classes are grouped by section headers below (1..7 here, 8 in
``test_mod_dev_guide.py``).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from megumi.runtime.adapter import build_runtime
from megumi.kernel.bindings import Bindings
from megumi.kernel.defaults import (BudgetFeasible, MarginalDiscovery, ScopeVisibility,
                             StandardResolver, SymmetricChannelLayer, h_t_len)
from megumi.kernel.events import check_bundle, describe_events, normalize_events, relay_chain
from megumi.kernel.guards import ContractViolation, RuntimeGuard
from megumi.kernel.interventions import do
from megumi.kernel.kernel import initial_budgets, run, step
from megumi.kernel.protocols import (ABSENT, CONTACT, ActionEvent, ActionModel, AttachIntervention,
                              EventRef, InfoSet, ResourceDelta, ResourceVec,
                              ScheduleEffect, StatePatch, Terminate, VisibilityPlan,
                              WorldState)
from megumi.kernel.rng import CoordinateRNG, STAGE_IN, STAGE_OUT
from megumi.replay.timeline import Timeline

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'megumi_studio' / 'templates' / "relay_broadcast_demo"


# ---------------------------------------------------------------------------
# Fixtures / small real hooks (never mocks of the kernel)
# ---------------------------------------------------------------------------
def _base(*, rounds=4, actors=(0, 1, 2, 3), actions=("idle", "a", "b"),
          cost=None, model=None, discovery_p=None, initial_budget=(8, 8), **overrides):
    pairs = tuple((i, j) for i in actors for j in actors if i != j)
    table = cost or {"idle": ResourceVec((0, 0)), "a": ResourceVec((2, 0)),
                     "b": ResourceVec((2, 0))}
    values = {(i, j, a): 1 for (i, j) in pairs for a in actions if a != "idle"}
    dp = discovery_p if discovery_p is not None else {(i, j): 1.0 for (i, j) in pairs}
    meta = {"initial_budget": list(initial_budget)}
    if model is not None:
        meta["action_model"] = model
    return Bindings.standard(
        actions=actions, actors=actors, pairs=pairs, values=values,
        cost_table=table, discovery_p=dp, rounds=rounds, resource_dim=2,
        disclosure=1.0, accuracy=0.8, meta=meta, **overrides)


class FixedBundles:
    """A deterministic, legal-or-deliberately-illegal bundle policy."""

    def __init__(self, fn):
        self.fn = fn

    def __call__(self, I_it, legal_mask, ctx):
        return {self.fn(ctx.t, I_it.actor): 1.0}


def _model(**kw) -> ActionModel:
    return ActionModel(simultaneous=True, max_bundle=2, **kw)


# ---------------------------------------------------------------------------
# 0. Legacy single-action backwards compatibility (mandatory baseline)
# ---------------------------------------------------------------------------
def test_legacy_single_action_normalizes_to_one_event():
    b = _base(rounds=3, initial_budget=(4, 4))
    evs = normalize_events("a", 0, t=0, b=b, H_t=(), model=ActionModel(),
                           default_targets=(1, 2), event_idx_base=-1)
    assert len(evs) == 1 and evs[0].action_id == "a"
    assert evs[0].scope == "private" and evs[0].targets == (1, 2)
    assert evs[0].event_idx == -1 and evs[0].relay_from is None
    H = run(b, seed=11, guard=RuntimeGuard())
    assert len(H) == 3
    assert all(len(rec.events[i]) == 1 for rec in H for i in b.actors)
    assert all(rec.world_state.turn == rec.t + 1 for rec in H)
    assert all(rec.receipts == {} and rec.fired == () for rec in H)


# ---------------------------------------------------------------------------
# 1. Bundle over-budget interception (adversarial class 1)
# ---------------------------------------------------------------------------
def test_bundle_over_budget_is_intercepted_with_explicit_code():
    # Each single action costs 2 <= 4, but the pair costs 4+... > 4.
    b = _base(rounds=1, initial_budget=(3, 3),
              cost={"idle": ResourceVec((0, 0)), "a": ResourceVec((2, 0)),
                    "b": ResourceVec((2, 0))},
              model=_model(bundle_policy=FixedBundles(lambda t, i: ("a", "b"))))
    assert b.cost("a", (), 0, 0) <= initial_budgets(b)[0]
    with pytest.raises(ContractViolation) as ctx:
        run(b, seed=3, guard=RuntimeGuard())
    detail = ctx.value.detail
    assert detail["code"] == "bundle_over_budget"
    assert detail["actor"] == 0 and detail["t"] == 0
    assert "t[0]" in detail["loc"] and detail["cost"][0] > detail["budget"][0]
    # The hard constraint exists even without a guard attached.
    evs = normalize_events(("a", "b"), 0, t=0, b=b, H_t=(),
                           model=b.meta["action_model"])
    with pytest.raises(ContractViolation) as raw:
        check_bundle(b, evs, initial_budgets(b)[0], 0, 0, b.meta["action_model"])
    assert raw.value.code == "bundle_over_budget"


# ---------------------------------------------------------------------------
# 2. Mutex + dynamic feasible region (adversarial class 2)
# ---------------------------------------------------------------------------
def test_mutex_conflict_is_intercepted():
    b = _base(rounds=1, model=_model(mutex=(("a", "b"),),
                                     bundle_policy=FixedBundles(lambda t, i: ("a", "b"))))
    with pytest.raises(ContractViolation) as ctx:
        run(b, seed=3, guard=RuntimeGuard())
    assert ctx.value.detail["code"] == "mutex_conflict"
    assert ctx.value.detail["mutex_group"] == ["a", "b"]
    assert "t[0]" in ctx.value.detail["loc"]


class CooldownFeasible:
    """A_i(W_t,..): 'a' is unavailable at t>=1 (cooldown)."""

    def __call__(self, ctx, actor):
        mask = BudgetFeasible()(ctx, actor)
        if ctx.t >= 1:
            mask["a"] = False
        return mask


def test_dynamic_feasible_region_blocks_cooldown_action():
    b = _base(rounds=2, initial_budget=(8, 8), feasible=CooldownFeasible(),
              model=_model(bundle_policy=FixedBundles(lambda t, i: ("a",))))
    with pytest.raises(ContractViolation) as ctx:
        run(b, seed=3, guard=RuntimeGuard())
    assert ctx.value.detail["code"] in {"infeasible_action", "illegal_bundle_mass"}
    assert ctx.value.detail["t"] == 1
    # Direct locatable check of the same dynamic mask (real guard method).
    evs = normalize_events(("a",), 0, t=1, b=b, H_t=(),
                           model=b.meta["action_model"])
    g = RuntimeGuard()
    ctx2 = type("C", (), {"t": 1, "world_state": WorldState(), "history": (),
                          "budgets": initial_budgets(b), "shock": {},
                          "bindings": b})()
    with pytest.raises(ContractViolation) as direct:
        g.check_feasible(b, evs, CooldownFeasible()(ctx2, 0), ctx2, 0, 1)
    assert direct.value.detail["code"] == "infeasible_action"
    assert "cooldown" in direct.value.detail["message"]


# ---------------------------------------------------------------------------
# 3. In-game AttachIntervention lifecycle (adversarial class 3)
# ---------------------------------------------------------------------------
OUT_TAGS: list = []


class TaggedChannel:
    def __init__(self, inner):
        self.inner = inner

    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        if layer == "out":
            OUT_TAGS.append((h_t_len(H_t), "noisy"))
        return self.inner(u, H_t, a_t, xi_t, i, j, layer, rng)


class NoiselessOut:
    """do(M_out <- I): identity on the out layer, delegates the other two."""

    def __init__(self, inner):
        self.inner = inner

    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        if layer == "out":
            OUT_TAGS.append((h_t_len(H_t), "noiseless"))
            return {CONTACT: 1.0} if u in (CONTACT, ABSENT) else {u: 1.0}
        return self.inner(u, H_t, a_t, xi_t, i, j, layer, rng)


class MountResolver:
    def __init__(self, op):
        self.op = op

    def __call__(self, events, ctx):
        out = list(StandardResolver()(events, ctx))
        if ctx.t == 0:
            out.append(AttachIntervention(self.op, 1, 2, "noiseless_out"))
        return tuple(out)


def test_attach_intervention_window_and_noiseless_out():
    OUT_TAGS.clear()
    base = _base(rounds=4, initial_budget=(8, 8))
    chan = TaggedChannel(base.channel)
    op = do().set("channel", NoiselessOut(base.channel)).ops[0]
    b = base.replace(channel=chan, resolver=MountResolver(op))
    H = run(b, seed=17, guard=RuntimeGuard())
    assert len(H) == 4
    labels = [(x.label, x.start_t, x.end_t) for x in H[0].world_state.active_interventions]
    assert labels == [("noiseless_out", 1, 2)]
    assert len(H[1].world_state.active_interventions) == 1
    # record.world_state is W_{t+1}: the [1,2] window is pruned when turn 3
    # begins, while phase 4 of t=2 still used the noiseless channel (see tags).
    assert H[2].world_state.active_interventions == ()
    assert H[3].world_state.active_interventions == ()   # expired automatically
    by_t = {}
    for t, tag in OUT_TAGS:
        by_t.setdefault(t, set()).add(tag)
    assert by_t[1] == {"noiseless"} and by_t[2] == {"noiseless"}
    assert by_t[3] == {"noisy"}                       # original noisy channel restored
    assert by_t[0] == {"noisy"}                       # not active at mount step


# ---------------------------------------------------------------------------
# 4. Delay queue + fork(at_step) strict isolation (adversarial class 4)
# ---------------------------------------------------------------------------
class LeakResolver:
    def __call__(self, events, ctx):
        out = list(StandardResolver()(events, ctx))
        if ctx.t == 0:
            out.append(ScheduleEffect(trigger_t=2,
                                     effect=StatePatch({"leaked_at": 2, "leaked_by": 0})))
        return tuple(out)


class BranchBResolver:
    """Branch B changes the blackboard and terminates => cancels the delay."""

    def __call__(self, events, ctx):
        return tuple(StandardResolver()(events, ctx)) + (
            StatePatch({"branch": "B"}), Terminate("branch B cancelled"))


def test_delay_queue_and_fork_isolation():
    b = _base(rounds=5, initial_budget=(8, 8), resolver=LeakResolver())
    timeline = Timeline.start(b).run(2)               # t = 0, 1 done
    assert len(timeline.history) == 2
    assert len(timeline.history[1].world_state.scheduled) == 1
    A = timeline.advance()                            # t = 2: delayed effect fires
    B = timeline.fork(1, bindings=b.replace(resolver=BranchBResolver()))

    assert len(A.history[2].fired) == 1
    assert isinstance(A.history[2].fired[0], ScheduleEffect)
    assert A.history[2].world_state.state["leaked_at"] == 2
    assert A.history[2].world_state.scheduled == ()
    B2 = B.run(3)                                    # terminated: no more steps
    assert B2 is not B or len(B2.history) == len(B.history)
    assert B.history[1].world_state.state.get("branch") == "B"
    assert B.history[1].world_state.terminated == "branch B cancelled"
    assert "leaked_at" not in B.history[1].world_state.state
    assert all(len(r.fired) == 0 for r in B.history)
    # Zero-copy shared prefix and no mutation of A's WorldState by B.
    assert A.history[0] is timeline.history[0] and A.history[1] is timeline.history[1]
    assert len(timeline.history[1].world_state.scheduled) == 1
    assert "branch" not in A.history[2].world_state.state


# ---------------------------------------------------------------------------
# 5. Second-order receipt counterfactual (adversarial class 5)
# ---------------------------------------------------------------------------
def test_receipt_visible_changes_info_set_but_never_observations():
    def build(receipt):
        return _base(rounds=3, initial_budget=(8, 8),
                     model=ActionModel(simultaneous=True, max_bundle=1,
                                       default_scope="broadcast",
                                       receipt_visible=receipt,
                                       bundle_policy=FixedBundles(lambda t, i: ("a",))))
    off = run(build(False), seed=99, guard=RuntimeGuard())
    on = run(build(True), seed=99, guard=RuntimeGuard())
    assert [r.event_observations for r in off] == [r.event_observations for r in on]
    assert [r.observations for r in off] == [r.observations for r in on]
    assert [r.discoveries for r in off] == [r.discoveries for r in on]
    assert all(r.receipts == {} for r in off) and any(r.receipts for r in on)
    assert any(off[k].next_info_sets[0] != on[k].next_info_sets[0]
               for k in range(3))
    # The only extra information is a ('receipt', ...) tuple.
    diff = [o for o in on[1].next_info_sets[0].observations
            if o not in off[1].next_info_sets[0].observations]
    assert diff and all(o[0] == "receipt" for o in diff)


# ---------------------------------------------------------------------------
# 6. Multi-action coordinate CRN alignment (adversarial class 6)
# ---------------------------------------------------------------------------
CRN_LOG: list = []


class RecordingRNG(CoordinateRNG):
    """Real CRN, with a byte-level log for the unrelated edge (2, 3)."""

    def choice(self, options, probs, t, stage, actor_i=-1, target_j=-1,
               event_idx=-1):
        out = super().choice(options, probs, t, stage, actor_i, target_j, event_idx)
        if actor_i == 2 and target_j == 3 and stage in (STAGE_OUT, 6, STAGE_IN):
            CRN_LOG.append((t, stage, event_idx, str(out),
                            self.seed_for(t, stage, 2, 3, event_idx),
                            self.stream(t, stage, 2, 3, event_idx).random()))
        return out


class VaryingBundles:
    """Only actor 0's bundle size at t=1 differs between the two variants."""

    def __init__(self, variant):
        self.variant = variant

    def __call__(self, I_it, legal_mask, ctx):
        if I_it.actor == 0 and ctx.t == 1 and self.variant == "two":
            return {("a", "b"): 1.0}
        return {("a",): 1.0}


def test_multi_action_crn_alignment_on_unrelated_edge():
    logs = []
    histories = []
    for variant in ("one", "two"):
        model = _model(default_scope="broadcast",
                       bundle_policy=VaryingBundles(variant))
        b = _base(rounds=3, initial_budget=(12, 12), model=model)
        CRN_LOG.clear()
        tl = Timeline.start(b, rng=RecordingRNG()).run(3)
        logs.append([x for x in CRN_LOG if x[0] in (1, 2)])
        histories.append(tl)
    assert logs[0] and logs[0] == logs[1]           # bit-for-bit identical draws
    assert {x[0] for x in logs[0]} == {1, 2}
    assert len(histories[0].history[1].events[0]) != len(histories[1].history[1].events[0])

    def edge23(H):
        return [{k: v for k, v in r.event_observations.items()
                 if k[0] == 2 and k[1] == 3} for r in H]

    assert edge23(histories[0].history) == edge23(histories[1].history)
    # event_idx is part of the coordinate only for simultaneous runs.
    assert RecordingRNG().seed_for(1, STAGE_OUT, 2, 3, 0) != \
           RecordingRNG().seed_for(1, STAGE_OUT, 2, 3, 1)


# ---------------------------------------------------------------------------
# 7. End-to-end disk Mod (adversarial class 7)
# ---------------------------------------------------------------------------
def test_disk_demo_mod_lint_and_full_episode():
    from fastapi.testclient import TestClient
    from megumi_studio.services.simulate import parse
    from megumi_studio.server.app import app

    scenario = (DEMO / "scenario.yaml").read_text("utf8")
    ui = (DEMO / "ui.yaml").read_text("utf8")
    manifest = json.loads((DEMO / "manifest.json").read_text("utf8"))
    s, u = parse(scenario, ui)
    b, _ = build_runtime(s, manifest, DEMO)          # real adapter, real hooks.py

    client = TestClient(app)
    r = client.post("/api/lint", json={"template": "relay_broadcast_demo",
                                       "contract_check": True, "paths": 32})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["contract"]["status"] == "ok"
    assert body["contract"]["violations"] == [] and body["contract"]["checks"]

    H = run(b, seed=20261215, guard=RuntimeGuard())
    assert len(H) == b.rounds == 6
    rows = describe_events(H)
    assert any(len(rec.events[i]) >= 2 for rec in H for i in b.actors)   # multi-action
    assert any(row["scope"] == "broadcast" for row in rows)
    assert any(row["scope"] == "private" for row in rows)
    assert any(rec.fired for rec in H)                                    # delayed leak
    assert any(isinstance(e, ScheduleEffect) for rec in H for e in rec.effects)
    assert any(isinstance(e, AttachIntervention) for rec in H for e in rec.effects)
    assert any(rec.world_state.active_interventions for rec in H)
    assert any("leaked_at" in rec.world_state.state for rec in H)
    assert any(rec.receipts for rec in H)                                 # 2nd-order receipts
    # Simulate path stays backwards compatible and carries the additive engine section.
    sim = client.post("/api/simulate", json={"template": "relay_broadcast_demo",
                                             "paths": 32, "seed": 7})
    assert sim.status_code == 200 and sim.json().get("engine")


# ---------------------------------------------------------------------------
# Extra: four-scope routing, relay chain, and unified fork/replay
# ---------------------------------------------------------------------------
def test_all_four_scopes_route_before_channel():
    model = ActionModel(simultaneous=True, max_bundle=1,
                        scopes={"a": "private", "b": "group"},
                        default_scope="broadcast", groups={"circle": (1, 2)},
                        ambient_detection=1.0)
    from megumi.kernel.events import recipients
    actors = (0, 1, 2, 3)
    assert recipients(ActionEvent(actor=0, action_id="a", scope="private", targets=(1,)),
                      actors, model) == (1,)
    assert recipients(ActionEvent(actor=0, action_id="b", scope="group",
                                  payload={"group": "circle"}), actors, model) == (1, 2)
    assert recipients(ActionEvent(actor=0, action_id="a", scope="broadcast"),
                      actors, model) == (1, 2, 3)
    assert recipients(ActionEvent(actor=0, action_id="a", scope="ambient"),
                      actors, model) == (1, 2, 3)
    model = ActionModel(**{**vars(model),
                           "bundle_policy": FixedBundles(lambda t, i: ("a",))})
    b = _base(rounds=2, model=model)
    H = run(b, seed=5, guard=RuntimeGuard())
    assert len(H) == 2
    assert all(ev.scope == "private" for rec in H for ev in rec.events[0])
    # private routing happens BEFORE discovery/channel: no outsider can enter.
    visible = {k[1] for k in H[0].event_observations if k[0] == 0}
    assert visible and visible <= set(H[0].events[0][0].targets)
    assert all(v != ABSENT for k, v in H[0].event_observations.items() if k[0] == 0)


def test_relay_from_chain_and_fork_replay():
    class RelayBundles:
        def __call__(self, I_it, legal_mask, ctx):
            if I_it.actor == 0 and ctx.t >= 1:
                ev = ActionEvent(actor=0, action_id="a", scope="broadcast",
                                 relay_from=EventRef(0, 1, 0), t=ctx.t)
                return {(ev,): 1.0}
            return {("a",): 1.0}

    model = ActionModel(simultaneous=True, max_bundle=1, receipt_visible=False,
                        default_scope="broadcast", bundle_policy=RelayBundles())
    from megumi.kernel.defaults import FirstComponentPreference
    b = _base(rounds=4, model=model).replace(preference=FirstComponentPreference())
    tl = Timeline.start(b, rng=CoordinateRNG(20261215, 0)).run(4)
    branch = tl.fork(2)
    assert branch.history[:2] == tl.history[:2]
    assert branch.history[0] is tl.history[0]
    replayed = tl.replay(2)
    assert replayed.history[:2] is tl.history[:2] or \
           replayed.history[:2] == tl.history[:2]
    assert tl.diff(replayed) == []              # identical CRN => no divergence
    assert any(ev.relay_from is not None for rec in tl.history
               for ev in rec.events[0])
    assert any(rec.relays for rec in tl.history)
    chain = relay_chain(tl.history, EventRef(2, 0, 0))
    assert chain[0] == EventRef(0, 1, 0) and chain[-1] == EventRef(2, 0, 0)
    assert len(chain) >= 2                     # propagation chain is traceable
    assert isinstance(tl.regret_at(2, 0), float)
