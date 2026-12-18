"""Exercise the installed SDK through Studio's real HTTP routes."""
from fastapi.testclient import TestClient

from megumi_studio.server.app import app

CLIENT = TestClient(app)
REQUEST = dict(template="saekano_shuraba", paths=32, seed=7)


def test_scoped_clamp_replays_and_forks_without_drift():
    interventions = [{"op": "clamp_budget", "actor": 0, "amount": 2,
                      "scope": {"t_from": 0, "t_to": 2}}]
    baseline = CLIENT.post("/api/replay/export", json=REQUEST).raise_for_status().json()
    result = CLIENT.post("/api/replay/export", json={**REQUEST, "interventions": interventions})
    exported = result.raise_for_status().json()
    assert exported["fingerprint"] != baseline["fingerprint"]
    assert exported["bundle"]["interventions"] == interventions
    body = {"bundle": exported["bundle"]}
    replay = CLIENT.post("/api/replay/import", json=body).raise_for_status().json()
    assert replay["fingerprint"] == exported["fingerprint"]
    branch = CLIENT.post("/api/replay/counterfactual", json={**body, "at_step": 0})
    comparison = branch.raise_for_status().json()
    assert comparison["first_divergence_step"] is None
    assert comparison["branch_fingerprint"] == exported["fingerprint"]


def test_engine_intervention_and_sandbox_refusal(monkeypatch):
    monkeypatch.setenv("MEGUMI_SANDBOX_MODE", "1")
    request = {**REQUEST, "interventions": [{"op": "clamp_budget", "actor": 0, "amount": 8}]}
    result = CLIENT.post("/api/engine/counterfactual", json=request).raise_for_status().json()
    assert result["interventions"] == ["clamp_budget(0)"]
    assert result["diverged_steps"][0] == 0
    request["interventions"] = [{"set": "policy", "value": "untrusted_module:choose"}]
    blocked = CLIENT.post("/api/engine/counterfactual", json=request)
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "sandbox_external_code_forbidden"
