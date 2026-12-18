import pytest
from megumi_studio.services.simulate import load,simulate,ROOT
from megumi.schemas import ScenarioTemplate


@pytest.mark.parametrize("name",["saekano_shuraba","megumi_prototype","hierarchy_report"])
def test_edge_isolation(name):
    s,u=load(ROOT/name)
    baseline=simulate(s,u,100)
    data=s.model_dump()
    edge=data['edges'][0]
    edge.update(noise=[0.31,None,0.53],disclosure=1)
    new=simulate(ScenarioTemplate.model_validate(data),u,100)
    assert baseline.layers[1:]==new.layers[1:]
    out,base,decode=new.layers[0]
    assert out[0][0]==0.31
    assert base==baseline.layers[0][1]
    assert decode[0][0]==pytest.approx(.53*s.controls.visibility)
    assert decode[-1]==[0,0,1]
    edge['noise']=[None,1.1,None]
    with pytest.raises(ValueError):
        ScenarioTemplate.model_validate(data)
