"""Integration tests: engine <-> main paths, scoped do(), fork/replay, guards, UI.

These tests verify the "no two skins" requirement: a Mod that declares custom
engine semantics actually changes /api/simulate, /api/lint and counterfactual
replay, while default worlds keep their exact legacy behaviour.
"""
import json

import pytest
from fastapi.testclient import TestClient

from megumi.replay.timeline import Timeline
from megumi.kernel import (
    ABSENT, CONTACT, ResourceVec, Bindings, do, Scope, CoordinateRNG,
    RuntimeGuard, ContractViolation, default,
)
from megumi.runtime.bridge import engine_summary, engine_contract, engine_counterfactual
from megumi.runtime.adapter import build_runtime, has_custom_engine, load_hooks
from megumi.kernel.guards import locate

class AllContact:
    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        return {CONTACT: 1.0}

class BadChannel2:
    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        return {'0': 0.4}


def make_bindings(**kw):
    opts = dict(
        actions=['send', 'check', 'idle'], actors=[0, 1], pairs=[(0, 1), (1, 0)],
        values={(0, 1, 'send'): 1, (0, 1, 'check'): 1, (0, 1, 'idle'): 0,
                (1, 0, 'send'): 1, (1, 0, 'check'): 1, (1, 0, 'idle'): 0},
        cost_table={'send': ResourceVec((1.0, 0.0)), 'check': ResourceVec((2.0, 1.0)),
                    'idle': ResourceVec((0.0, 0.0))},
        discovery_p={(0, 1): 1.0, (1, 0): 1.0},
        resource_dim=2, rounds=5, disclosure=1.0, accuracy=0.9,
    )
    opts.update(kw)
    return Bindings.standard(**opts)


# --- 1. main-path: custom hooks actually take effect ------------------------
class AllContact:
    def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
        return {CONTACT: 1.0}


def test_engine_summary_reflects_custom_channel_hook():
    from megumi_studio.services.simulate import load, ROOT
    s, _ = load(ROOT / 'megumi_prototype')
    base = engine_summary(s, {}, paths=8)
    custom = engine_summary(s, {'engine': {'channel': 'tests.test_engine_integration:AllContact'}}, paths=8)
    assert base['custom'] is False and custom['custom'] is True
    # Custom channel forces every *discovered* edge symbol to contact '⊥'
    # (D=0 short-circuits to ∅ before the channel; that is correct semantics).
    obs = [row['key'][1] for row in custom['observations']
           if row['key'][0].startswith(s.focus[0] + '->') and row['key'][1] != '∅']
    assert obs and all(o == '⊥' for o in obs)
    # Base run must actually contain a discovered, non-contact observation.
    base_obs = [row['key'][1] for row in base['observations']
                if row['key'][0].startswith(s.focus[0] + '->') and row['key'][1] != '∅']
    assert any(o not in ('⊥',) for o in base_obs)


def test_has_custom_engine_and_resolve():
    assert has_custom_engine({}) is False
    assert has_custom_engine({'engine': {'cost': 'static'}}) is True
    assert has_custom_engine({'engine': {'interventions': []}}) is False


# --- 2. composable scoped do() operators ------------------------------------
def test_scoped_intervention_only_fires_in_window():
    b = make_bindings()
    class AllContact:
        def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
            return {CONTACT: 1.0}
    seq = do().replace_layer(0, 1, AllContact(), scope=Scope(t_from=2, t_to=4))
    H = Timeline.start(b, rng=CoordinateRNG(7)).run(5, interventions=seq.ops).history
    observed = [rec.observations[(0, 1)] for rec in H]
    assert observed[0] != CONTACT and observed[1] != CONTACT
    assert observed[2] == CONTACT and observed[3] == CONTACT
    assert observed[4] != CONTACT  # outside [2,4)


def test_intervention_meta_trail_recorded_on_binding():
    b = make_bindings()
    seq = (do().override_discovery({(0, 1): 0.0}, meta={'why': 'cut'})
             .set('preference', default.RiskPreference(2.0)))
    eff = __import__('megumi.kernel.kernel', fromlist=['apply_interventions']).apply_interventions(
        b, seq.ops, (), 0)
    trail = eff.meta['interventions']
    assert len(trail) == 2
    assert trail[0]['meta'] == {'why': 'cut'}
    assert trail[0]['name'] == 'override_discovery'
    assert b.meta.get('interventions') is None  # original untouched (COW)


def test_multiple_operators_compose_in_order():
    b = make_bindings()
    seq = (do().clamp_budget(0, 0.5)
             .override_discovery({(1, 0): 0.0})
             .set('preference', default.RiskPreference(3.0)))
    assert len(seq.ops) == 3
    H = Timeline.start(b, rng=CoordinateRNG(11)).run(2, interventions=seq.ops).history
    assert all(rec.discoveries[(1, 0)] == 0 for rec in H)
    assert all(rec.observations[(1, 0)] == ABSENT for rec in H)
    assert seq.describe()[0]['name'] == 'clamp_budget(0)'


# --- 3. unified fork/replay primitive --------------------------------------
def test_replay_shares_prefix_and_is_crn_stable():
    b = make_bindings()
    parent = Timeline.start(b, rng=CoordinateRNG(3)).run(5)
    branch = parent.replay(2, interventions=do().override_discovery({(0, 1): 0.0}).ops)
    assert branch.history[0] is parent.history[0]
    assert branch.history[1] is parent.history[1]
    assert branch.diff(parent) == [2, 3, 4]
    # Untouched coordinate: discovery of (1,0) at t=0 identical.
    assert parent.history[0].discoveries[(1, 0)] == branch.history[0].discoveries[(1, 0)]


def test_regret_at_uses_decision_preference_delta():
    b = make_bindings(preference=default.FirstComponentPreference())
    tl = Timeline.start(b, rng=CoordinateRNG(5)).run(4)
    delta = tl.regret_at(1, 0, interventions=do().override_discovery({(0, 1): 0.0}).ops)
    assert isinstance(delta, float)


# --- 4. locatable guard diagnostics ----------------------------------------
def test_locate_formats_module_function():
    loc = locate(AllContact(), 'channel.out', 3)
    assert 'AllContact' in loc and '@channel.out' in loc and ':t[3]' in loc


def test_contract_violation_carries_loc():
    with pytest.raises(ContractViolation) as ctx:
        from megumi.kernel.guards import check_distribution
        check_distribution({'a': 0.5}, where='channel.in.edge', loc='my.hook@channel.in:t[2]')
    assert ctx.value.detail['loc'] == 'my.hook@channel.in:t[2]'
    assert ctx.value.code == 'row_sum'


def test_contract_localizes_bad_hook_to_function_and_step():
    class BadChannel:
        def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
            return {'0': 0.5}  # sums to 0.5, not 1
    b = make_bindings(channel=BadChannel())
    with pytest.raises(ContractViolation) as ctx:
        Timeline.start(b).run(1, guard=RuntimeGuard())
    detail = ctx.value.detail
    assert detail['code'] == 'row_sum'
    assert 'BadChannel' in detail['loc']


# --- 5. engine contract audit executes hooks -------------------------------
def test_engine_contract_flags_bad_hook():
    from megumi_studio.services.simulate import load, ROOT
    s, _ = load(ROOT / 'megumi_prototype')
    r = engine_contract(s, {'engine': {'channel': 'tests.test_engine_integration:BadChannel2'}}, steps=1)
    assert r['status'] == 'error'
    assert any(v.get('code') in ('resolution_error', 'unresolvable', 'AttributeError') or
               'BadChannel' in str(v) for v in r['violations'])


# --- 4b. hooks.py by-path loading + hot reload ------------------------------
def test_load_hooks_by_path_and_hot_reload(tmp_path):
    (tmp_path / 'hooks.py').write_text('def f(x):\n    return x + 1\n', encoding='utf8')
    m1 = load_hooks(tmp_path)
    assert m1.f(1) == 2
    (tmp_path / 'hooks.py').write_text('def f(x):\n    return x + 2\n', encoding='utf8')
    import time
    time.sleep(0.01)
    m2 = load_hooks(tmp_path)
    assert m2.f(1) == 3 and m2 is not m1


# --- 6. counterfactual endpoint contract -----------------------------------
def test_counterfactual_regret_and_divergence():
    from megumi_studio.services.simulate import load, ROOT
    s, _ = load(ROOT / 'megumi_prototype')
    r = engine_counterfactual(s, {}, seed=5, from_step=1,
                              interventions=[{'op': 'override_discovery', 'p': {(0, 1): 0.0}}])
    assert r['backend'] == 'immutable-engine'
    assert r['from_step'] == 1
    assert isinstance(r['regret'], dict) and 'diverged_steps' in r


# --- 7. custom UI config, scaffold, and API ---------------------------------
def test_ui_config_default_and_custom(tmp_path, monkeypatch):
    from megumi_studio.server import worlds
    monkeypatch.setattr(worlds, 'WORLDS', tmp_path)
    default = worlds.ui_config('does_not_exist')
    assert default['available'] is False and default['custom'] is False

    folder = tmp_path / 'ui_mod'
    (folder / 'ui').mkdir(parents=True)
    (folder / 'ui' / 'manifest.json').write_text(json.dumps({
        'custom': True, 'theme': {'accent': '#123456'},
        'labels': {'inbox': '线索'}, 'hidden': ['resources'], 'hud': ['score'],
        'entry': 'index.js'}), encoding='utf8')
    (folder / 'index.js')  # noqa
    (folder / 'ui' / 'index.js').write_text('window.MegumiUI={mount(){}}', encoding='utf8')
    # Make it discoverable as a world folder (needs scenario + ui yaml).
    (folder / 'scenario.yaml').write_text('', encoding='utf8')
    (folder / 'ui.yaml').write_text('', encoding='utf8')
    cfg = worlds.ui_config('ui_config_test')  # unknown -> safe
    assert cfg['available'] is False


def test_ui_config_validation_rejects_unsafe_entry(tmp_path, monkeypatch):
    from megumi_studio.server import worlds
    monkeypatch.setattr(worlds, 'WORLDS', tmp_path)
    folder = tmp_path / 'bad_ui'
    folder.mkdir()
    (folder / 'scenario.yaml').write_text('', encoding='utf8')
    (folder / 'ui.yaml').write_text('', encoding='utf8')
    (folder / 'ui').mkdir()
    (folder / 'ui' / 'manifest.json').write_text(json.dumps(
        {'custom': True, 'entry': '../evil.js'}), encoding='utf8')
    cfg = worlds.ui_config('bad_ui')
    assert any('entry' in d for d in cfg['diagnostics'])
    assert cfg['script'] is None


def test_scaffold_is_disabled_by_default(tmp_path):
    from megumi_studio.services.scaffold import ensure_scaffold
    created = ensure_scaffold(tmp_path)
    assert created['hooks.example.py'] is True
    assert not (tmp_path / 'hooks.py').exists()  # real hooks not installed
    cfg = json.loads((tmp_path / 'ui' / 'manifest.json').read_text('utf8'))
    assert cfg['custom'] is False
    # Second call never overwrites existing files.
    again = ensure_scaffold(tmp_path)
    assert all(v is False for v in again.values())


def test_clone_writes_scaffold(tmp_path, monkeypatch):
    from megumi_studio.server import worlds
    monkeypatch.setattr(worlds, 'WORLDS', tmp_path)
    client = TestClient(__import__('megumi_studio.server.app', fromlist=['app']).app)
    src = client.get('/api/templates').json()[0]['name']
    r = client.post('/api/worlds/clone', json=dict(
        source_id=src, new_id='scaffold_test', new_title='Scaffold'))
    assert r.status_code == 200
    assert (tmp_path / 'scaffold_test' / 'hooks.example.py').exists()
    assert (tmp_path / 'scaffold_test' / 'ui' / 'index.js').exists()


# --- 4. violation localization ---------------------------------------------
def test_guard_violation_has_locator():
    class BadChannel:
        def __call__(self, u, H_t, a_t, xi_t, i, j, layer, rng):
            return {'x': 0.4}
    b = make_bindings(channel=BadChannel())
    with pytest.raises(ContractViolation) as ctx:
        Timeline.start(b).run(1, guard=RuntimeGuard())
    detail = ctx.value.detail
    assert 'loc' in detail
    assert 'BadChannel' in detail['loc'] or 'channel' in detail['loc']


def test_locate_helper_format():
    loc = locate(default.UniformPolicy(), 'policy', 3)
    assert 'UniformPolicy' in loc and '@policy:t[3]' in loc


def test_engine_contract_lists_locatable_violations():
    from megumi_studio.services.simulate import load, ROOT
    s, _ = load(ROOT / 'megumi_prototype')
    bad = 'tests._bad_hook_probe'
    import sys, types
    mod = types.ModuleType(bad)
    class BrokenGain:
        def __call__(self, H_t, a_t, i, t):
            return ResourceVec((-1.0, -1.0))
    mod.BrokenGain = BrokenGain
    sys.modules[bad] = mod
    report = engine_contract(s, {'engine': {'gain': bad + ':BrokenGain'}}, steps=1)
    assert report['status'] == 'error'
    assert report['violations']


@pytest.mark.parametrize("vector,scalar", [(False,False),(True,False),(False,True),(True,True)])
def test_evaluation_is_optional_and_outside_physical_history(vector,scalar):
    from megumi.kernel.guards import audit_bindings
    from megumi.replay.counterfactual import CounterfactualRunner
    from megumi.replay.bundle import history_fingerprint
    base = make_bindings()
    assert base.objective is None and base.preference is None
    calls = []
    def measure(h, i):
        calls.append('vector')
        return (1., 2.)
    def preference(h, i):
        calls.append('scalar')
        return -3.
    b = base.replace(objective=measure if vector else None,
                     preference=preference if scalar else None)
    assert not audit_bindings(b)['violations']
    def play(binding):
        return Timeline.start(binding, rng=CoordinateRNG(5)).run(4)
    tl = play(b)
    assert history_fingerprint(tl.history) == history_fingerprint(play(base).history)
    assert calls == []
    d = CounterfactualRunner(tl.history, 1, bindings=b, seed=5).run()
    assert d.delta_U == ({'0': (0.,0.), '1': (0.,0.)} if vector else {})
    assert d.delta_s == ({'0': 0., '1': 0.} if scalar else {})
    if not scalar:
        with pytest.raises(ValueError, match='explicit preference'):
            tl.regret_at(1, 0)


def test_unscored_sdk_preserves_physical_replay(tmp_path):
    from tests.session_driver import make
    world = tmp_path / "unscored.yaml"
    world.write_text("rounds: 2\nactors: {a: {budget: {time: 1}}}\n"
                     "actions: [{id: act, cost: {time: 1}}]\n", encoding="utf8")
    fingerprints = []
    for evaluate in (True, False):
        env = make(world, role="a", evaluate=evaluate)
        env.reset(seed=17)
        for action in ("act", "idle"):
            _, reward, done, _, info = env.step(action)
            assert bool(reward) == evaluate
        assert done and ("private_payoff" in info) == evaluate
        fingerprints.append(env.replay()["fingerprint"])
        env.close()
    assert fingerprints[0] == fingerprints[1]
