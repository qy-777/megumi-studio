"""Acceptance tests for the desktop Studio upgrade (schemas, storage, API, shell)."""
import base64
import io
import json
import socket
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from megumi.schemas import ScenarioTemplate, UITemplate
from megumi_studio.services.attribution import equilibrium, regret_analysis, replay
from megumi_studio.services.lint import lint
from megumi_studio.services.simulate import ROOT, load, parse
from megumi_studio.services.world import World
from megumi_studio.server import storage, worlds
from megumi_studio.server.app import app

client = TestClient(app)
FLAGSHIP = ('安艺伦也', '加藤惠', '英梨梨', '霞之丘诗羽', '吃瓜社员')


def test_flagship_cast_and_role_actions():
    s, u = load(ROOT / 'saekano_shuraba')
    assert set(u.roles.values()) == set(FLAGSHIP)
    assert '加藤惠' in u.roles.values()
    assert all('惠' in s.actors[k].persona or '惠' in u.role_actions[k].get('send', '')
               for k in [key for key, v in u.roles.items() if v == '加藤惠'])
    assert all(k in u.role_actions for k in s.actors)
    assert len(s.actors) == 5 and len(s.edges) == 9
    assert u.theatre.lines['rumor'] and u.theatre.voices
    # Distinct A_i per role, no role loses the free silent action.
    spaces = {k: s.actor_actions(k) for k in s.actors}
    assert len(set(map(tuple, spaces.values()))) >= 2
    assert spaces['tomoya'] == ['send', 'check', 'idle']
    assert all('idle' in v for v in spaces.values())
    assert all(any(a.id in v and a.cost == (0, 0) and a.signal is None
                   for a in s.action_pool()) for v in spaces.values())


def test_action_space_isolation_and_custom_actions():
    s, u = load(ROOT / 'saekano_shuraba')
    w = World(s, 7, 1)
    assert w.allowed.shape == (5, len(s.action_pool()))
    assert not w.allowed[w.names.index('megumi'), w.ids.index('check')]
    assert w.legal(w.names.index('megumi'))[0, w.ids.index('check')] == False
    view = client.post('/api/play/start', json={'template': 'saekano_shuraba',
                                                'human_role': 'megumi', 'seed': 7}).json()
    assert set(a['id'] for a in view['actions']) == {'send', 'idle'}
    assert view['actions'][0]['label'] == u.role_actions['megumi'][view['actions'][0]['id']]
    assert client.post('/api/play/step', json={'session_id': view['session_id'],
        'action_id': 'check'}).status_code == 422
    # Declarations may also introduce new Action objects into the shared pool.
    data = s.model_dump()
    data['actors']['megumi']['actions'] = ['send', 'idle',
        dict(id='whisper', cost=[1, 1], signal=1, verify=False)]
    custom = ScenarioTemplate.model_validate(data)
    assert 'whisper' in [a.id for a in custom.action_pool()]
    assert 'whisper' in custom.actor_actions('megumi')
    assert 'whisper' not in custom.actor_actions('tomoya')
    ui = u.model_copy(deep=True)
    ui.actions['whisper'] = '小声说'
    ui.role_actions['megumi']['whisper'] = '小声说'
    ui.match(custom)
    custom_ui = client.post('/api/validate', json={'scenario': json.dumps(data),
                                                   'ui': ui.model_dump_json()})
    assert custom_ui.status_code == 200


def test_theory_parameters_and_single_edge_matrices():
    s, u = load(ROOT / 'saekano_shuraba')
    t = s.theory
    for key in ('matrices', 'meta_fp', 'source_attrition', 'joint_det_corr',
                'silence_as_neg', 'memory_window', 'open_exit'):
        assert key in type(t).model_fields
    for key in ('detection', 'disclosure', 'noise', 'matrices'):
        assert key in type(s.edges[0]).model_fields
    data = s.model_dump()
    data['theory'].update(meta_fp=.2, source_attrition=.3, joint_det_corr=.4,
                          silence_as_neg=True, memory_window=2, open_exit=True)
    data['edges'][0]['matrices'] = [None, [[.7, .3], [.2, .8]], None]
    noisy = ScenarioTemplate.model_validate(data)
    assert noisy.theory.meta_fp == .2
    base = World(s, 11, 64)
    # Validate the independent matrix edit, then explicitly reject the unsupported combination.
    other = World(noisy.model_copy(update={'theory':s.theory}), 11, 64)
    assert other.layers[0] != base.layers[0]
    assert client.post('/api/validate',json={'scenario':other.s.model_dump_json(),
        'ui':u.model_dump_json()}).status_code==200
    rejected=client.post('/api/validate',json={'scenario':json.dumps(data),'ui':u.model_dump_json()})
    assert rejected.status_code==422 and 'theory.meta_fp' in rejected.text
    assert client.post('/api/validate', json={'scenario': json.dumps(
        {**data, 'theory': {**data['theory'], 'meta_fp': 1.4}}),
        'ui': u.model_dump_json()}).status_code == 422


def test_sqlite_branch_and_cold_restore():
    first = client.post('/api/play/start', json={'template': 'saekano_shuraba',
                                                 'human_role': 'tomoya', 'seed': 31}).json()
    sid = first['session_id']
    row = storage.session(sid)
    assert row and row['template'] == 'saekano_shuraba' and row['role'] == 'tomoya'
    view = first
    for t in range(8):
        view = client.post('/api/play/step', json={'session_id': sid, 'round': t+1,
            'action_id': view['legal_actions'][0]}).json()
    assert view['done']
    assert storage.snapshot(sid, 4) and storage.latest_snapshot(sid)[0] == 8
    result = client.post('/api/play/reveal', json={'session_id': sid}).json()
    assert result['endings']['total'] >= 1
    branch = client.post('/api/play/branch', json={'session_id': sid, 'round': 4})
    assert branch.status_code == 200
    data = branch.json()
    assert data['round'] == 5 and data['branch_round'] == 4
    assert len(data['lineage']) == 2 and data['lineage'][0]['id'] == sid
    assert storage.session(data['session_id'])['parent'] == sid
    # A branch is an independent readable timeline, not the parent's view.
    assert len(json.loads(storage.session(data['session_id'])['log'])) == 4
    assert client.post('/api/play/reveal',
                       json={'session_id': data['session_id']}).status_code == 409
    assert client.post('/api/play/step', json={'session_id': data['session_id'],
        'round': 5, 'action_id': data['legal_actions'][0]}).status_code == 200
    assert client.post('/api/play/branch', json={'session_id': sid, 'round': 24}).status_code == 404
    from megumi_studio.server.play import from_storage
    restored = from_storage(sid)
    assert restored is not None and restored.w.turn == 8 and len(restored.log) == 8


def test_regret_attribution_and_both_solvers():
    s, u = load(ROOT / 'saekano_shuraba')
    w = World(s, 71, 1)
    log = []
    score = 0.
    i = w.names.index('tomoya')
    for _ in range(s.rounds):
        w.advance(w.decisions())
        score += float(w.personal(i)[0])
        rec = w.record()
        rec['round'] = w.turn
        rec['attention'] = dict(zip(w.names, w.energy[0].tolist()))
        rec.update(inboxes={a: w.inbox(j) for j, a in enumerate(w.names)})
        log.append(rec)
    actions = [r['actions']['tomoya'] for r in log]
    assert replay(s, 'tomoya', 71, actions)['score'] == pytest.approx(score/s.rounds)
    report = regret_analysis(s, 'tomoya', 71, log)
    assert set(report['most_regretted']) >= {'round', 'actual', 'alternative', 'gain'}
    assert len(report['attribution']) >= 8 and all('share' in x for x in report['attribution'])
    assert 0 <= sum(x['share'] for x in report['attribution']) <= 1+1e-6
    assert report['explanation']
    best = client.post('/api/solve/best_response', json={'template': 'saekano_shuraba',
        'target_role': 'tomoya', 'seed': 71, 'paths': 128}).json()
    assert best['candidates'] == 81 and 'improvement' in best
    eq = client.post('/api/solve/equilibrium', json={'template': 'saekano_shuraba',
        'paths': 128, 'iterations': 12}).json()
    assert eq['method'] == 'cfr_plus_teaching' and eq['iterations'] == 12
    assert set(eq['roles']) == set(s.actors)
    assert all({'mean', 'cvar10'} <= set(v) for v in eq['roles'].values())
    assert eq['regret']['final'] <= eq['regret']['initial'] + 1e-9
    assert len(eq['policy']) == len(s.actors)


def test_world_lint():
    s, u = load(ROOT / 'saekano_shuraba')
    report = lint(s, u, 20261215, 256)
    assert report['status'] in ('ok', 'warn')
    assert report['seconds'] < 1
    assert {c['name'] for c in report['checks']} >= {'配置键完整性', '死动作', '退化边', '无影响参数'}
    assert client.post('/api/lint', json={'template': 'saekano_shuraba'}).json()['status'] == report['status']


def test_megumi_import_export(tmp_path, monkeypatch):
    monkeypatch.setattr(worlds, 'WORLDS', tmp_path / 'worlds')
    (tmp_path / 'worlds').mkdir()
    r = client.post('/api/worlds/export', json={'name': 'club_pack',
                                                'template': 'saekano_shuraba'})
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert set(z.namelist()) == {'manifest.json', 'scenario.yaml', 'ui.yaml'}
        manifest = json.loads(z.read('manifest.json'))
    assert manifest['format'] == 'megumi-mod' and manifest['actors'] == ['tomoya', 'megumi', 'eriri', 'utaha', 'bystander']
    manifest['name'] = 'imported_pack'
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        docs = {n: z.read(n) for n in z.namelist()}
    docs['manifest.json'] = json.dumps(manifest, ensure_ascii=False).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for k, v in docs.items():
            z.writestr(k, v)
    res = client.post('/api/worlds/import', json={'filename': 'imported_pack.megumi',
        'content': base64.b64encode(out.getvalue()).decode()})
    assert res.status_code == 200 and res.json()['name'] == 'imported_pack'
    assert (tmp_path / 'worlds' / 'imported_pack' / 'scenario.yaml').is_file()
    assert client.post('/api/validate', json={'template': 'imported_pack'}).status_code == 200
    assert client.post('/api/worlds/import', content=b'bad',
                       headers={'x-filename': 'bad.zip'}).status_code == 422


def test_ai_presets_masked():
    presets = client.get('/api/ai-presets').json()
    assert {'ollama', 'openai'} <= {p['id'] for p in presets}
    assert '11434' in next(p['base_url'] for p in presets if p['id'] == 'ollama')
    assert all('api_key' not in p and 'api_key_masked' in p for p in presets)
    assert client.post('/api/ai-presets',json={'id':'ollama','api_key':'secret-1234'}).status_code==400
    assert not storage.ai_preset('ollama', reveal=True)['api_key']
    storage.put_ai_preset('ollama', api_key='')
    assert client.get('/api/ai-presets').json()[0]['configured'] is False


def test_desktop_readiness_does_not_scan_local_mods(monkeypatch):
    from megumi_studio.desktop import app as desktop
    from megumi_studio.server import worlds
    scans = []
    original = worlds.listing

    def tracked():
        scans.append(True)
        return original()

    monkeypatch.setattr(worlds, 'listing', tracked)
    port = desktop.free_port(0)
    server, thread = desktop.start_server(port)
    try:
        assert desktop.wait_for_listener(server, thread)
        assert desktop.request(port, '/')[0] == 200
        assert not scans
        assert json.loads(desktop.request(port, '/api/health')[1])['status'] == 'ok'
        assert scans
    finally:
        desktop.stop(server, thread)
    assert not desktop.wait_for_listener(server, thread)


def test_desktop_check():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    root = Path(__file__).resolve().parents[1]
    import os
    env = dict(os.environ, PYTHONPATH="")
    proc = subprocess.run([sys.executable, '-I', '-m','megumi_studio.desktop.app', '--check', '--port', str(port)],
                          cwd=root, env=env, capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report['ok'] and report['index'] and report['assets'] >= 1 and report['page']
