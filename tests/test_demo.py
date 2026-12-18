import pytest
from megumi_studio.services.simulate import ROOT,load,simulate,SimulationBundle


def test_contract():
    s,u=load(ROOT/'megumi_prototype')
    b=simulate(s,u,100)
    assert SimulationBundle.model_validate_json(b.model_dump_json())==b
    assert b==simulate(s,u,100)
    assert {x for t in b.sample_traces for r in t for x in r.observations}=={'∅','⊥',0,1}
    assert all(min(r.remaining.values())>=0 for t in b.sample_traces for r in t)
    assert all(x.cvar10<=x.mean+1e-10 for x in b.stats.values())
    assert b.presets['visibility']['0']['score'].mean==0
    with pytest.raises(ValueError):
        simulate(s,u,100,overrides={'bad':1})
