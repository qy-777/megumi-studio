from fastapi.testclient import TestClient
from megumi_studio.server import worlds
from megumi_studio.server.app import app


def test_mod_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(worlds, 'WORLDS', tmp_path)
    client = TestClient(app)
    assert client.get('/api/worlds/info').json()['path'] == str(tmp_path)
    assert not client.post('/api/worlds/open_dir').json()['opened']
    body = dict(source_id=client.get('/api/templates').json()[0]['name'],
                new_id='copy_test', new_title='First')
    assert client.post('/api/worlds/clone', json=body).status_code == 200
    assert client.post('/api/worlds/clone', json=body).status_code == 409
    ui = tmp_path / 'copy_test' / 'ui.yaml'
    original = ui.read_text('utf8')
    ui.write_text('title: [', 'utf8')
    result = client.post('/api/worlds/reload').json()
    assert 'ui.yaml' in result['errors'][0]['error']
    assert all(t['name'] != 'copy_test' for t in result['worlds'])
    ui.write_text(original.replace('First', 'Second'), 'utf8')
    result = client.post('/api/worlds/reload').json()
    assert not result['errors']
    assert any(t['title'] == 'Second' for t in result['worlds'])
