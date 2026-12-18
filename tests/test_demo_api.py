from time import perf_counter
from fastapi.testclient import TestClient
from megumi_studio.server.app import app
from megumi.schemas import SimulationBundle

client=TestClient(app)


def test_api():
    r=client.get('/api/templates')
    assert r.status_code==200
    d=r.json()[0]
    body=dict(scenario=d['scenario'],ui=d['ui'],paths=128,overrides={'visibility':0})
    assert client.post('/api/validate',json=body).json()=={'valid':True}
    for payload in (body,{'template':d['name']}):
        start=perf_counter()
        response=client.post('/api/simulate',json=payload)
        elapsed=perf_counter()-start
        print(payload.get('paths',1024),elapsed)
        assert response.status_code==200 and elapsed<2
        b=SimulationBundle.model_validate(response.json())
        if payload==body:
            assert b.stats['score'].mean==0
    bad=client.post('/api/validate',json={'ui':'bad: ['})
    assert bad.status_code==422 and 'line' in bad.text
    assert client.post('/api/simulate',json={'template':'../'}).status_code==422
