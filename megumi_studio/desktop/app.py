"""MEGUMI Studio desktop shell: local FastAPI backend + native PyWebView window.

The web UI only ever speaks standard HTTP to 127.0.0.1; there is no private
bridge and no remote listener. ``--check`` performs a headless API smoke test
and exits, and works identically inside the frozen executable.
"""
import argparse
import json
import logging
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import os
from megumi_studio.desktop import paths

ROOT = paths.bundle_root()

WINDOW_TITLE = 'MEGUMI Studio'
WINDOW_SIZE = (1360, 860)
MIN_SIZE = (1024, 680)
PREFERRED_PORT = int(os.getenv("MEGUMI_PORT", "0"))


def _redirect_gui_streams():
    """GUI builds have no console; None streams must not crash logging/uvicorn."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = paths.log_path().open('a', encoding='utf8', errors='replace')
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
    logging.basicConfig(level=logging.WARNING, stream=stream,
                        format='%(asctime)s %(levelname)s %(name)s: %(message)s')


_redirect_gui_streams()


def free_port(preferred=PREFERRED_PORT):
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(('127.0.0.1', port))
                return sock.getsockname()[1]
            except OSError:
                continue
    return preferred


def start_server(port):
    import uvicorn
    # log_config=None keeps uvicorn on standard logging, which is safe when
    # stdout/stderr are absent (console=False on Windows/macOS).
    config = uvicorn.Config('megumi_studio.server.app:app', host='127.0.0.1', port=port,
                            log_level='warning', access_log=False,
                            log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread


def request(port, path, payload=None, timeout=60):
    url = f'http://127.0.0.1:{port}{path}'
    data = None if payload is None else json.dumps(payload).encode('utf8')
    headers = {'Content-Type': 'application/json'} if data else {}
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers),
                                timeout=timeout) as response:
        return response.status, response.read()


def wait_for_listener(server, thread, timeout=25):
    """Uvicorn signals readiness after binding. /api/health scans the entire Mod library."""
    deadline = time.monotonic() + timeout
    while thread.is_alive() and time.monotonic() < deadline:
        if server.started:
            return True
        thread.join(timeout=.05)
    return False


def stop(server, thread, timeout=5):
    server.should_exit = True
    thread.join(timeout)


def static_report():
    dist = paths.static_dir()
    index = dist / 'index.html'
    folder = dist / 'assets'
    assets = sorted(folder.glob('*')) if folder.is_dir() else []
    return index.is_file(), len(assets)


def probe(port):
    """Five-endpoint gate plus static index, as required by the frozen build."""
    index, assets = static_report()
    report = dict(index=index, assets=assets, page=False)
    try:
        code, body = request(port, '/api/templates')
        templates = json.loads(body)
        report['templates'] = code == 200 and isinstance(templates, list) and bool(templates)
        name = templates[0]['name'] if templates else 'saekano_shuraba'
        code, body = request(port, '/api/simulate',
                             {'template': name, 'paths': 64, 'seed': 20261215})
        sim = json.loads(body)
        report['simulate'] = code == 200 and 'stats' in sim
        role = next(iter(json.loads(_actor_keys(templates[0]['scenario']))))
        code, body = request(port, '/api/solve/best_response',
                             {'template': name, 'target_role': role, 'paths': 64})
        best = json.loads(body)
        report['best_response'] = code == 200 and 'improvement' in best
        code, body = request(port, '/api/solve/equilibrium',
                             {'template': name, 'paths': 64, 'iterations': 50})
        eq = json.loads(body)
        report['equilibrium'] = code == 200 and 'regret' in eq
        home = json.loads(request(port, '/api/worlds/info')[1])['path']
        copy_id = 'probe_' + __import__('uuid').uuid4().hex[:10]
        clone = json.loads(request(port, '/api/worlds/clone', {
            'source_id': name, 'new_id': copy_id, 'new_title': 'Probe'})[1])
        listing = json.loads(request(port, '/api/worlds/reload', {})[1])
        opened = json.loads(request(port, '/api/worlds/open_dir', {})[1])
        report['mods'] = (clone['name'] == copy_id and opened == dict(path=home, opened=False)
                          and any(t['name'] == copy_id for t in listing['worlds']))
        report['lint'] = request(port, '/api/lint', {'template': copy_id})[0] == 200
        roster=json.loads(_actor_keys(templates[0]['scenario']))
        start=json.loads(request(port,'/api/seats/start',dict(template=name,
            seats={str(i):'script' for i in range(len(roster))}))[1])
        _,stream=request(port,'/api/seats/advance',dict(session_id=start['session_id'],command='auto'))
        last=json.loads(stream.strip().splitlines()[-1][6:])
        bundle=last['bundle']
        restored=json.loads(request(port,'/api/replay/import',{'bundle':bundle})[1])
        report['seats_replay_v2']=bundle['version']==2 and restored['fingerprint']==bundle['fingerprint']
        import yaml
        for item in templates:
            if item.get('origin')!='template' or not yaml.safe_load(item['ui']).get('stage'):
                continue
            world=yaml.safe_load(item['scenario'])
            start=json.loads(request(port,'/api/seats/start',dict(template=item['name'],
                seats={str(i):'script' for i in range(len(world['actors']))}))[1])
            _,stream=request(port,'/api/seats/advance',dict(session_id=start['session_id'],command='auto'))
            replay=json.loads(stream.strip().splitlines()[-1][6:])['bundle']
            restored=json.loads(request(port,'/api/replay/import',{'bundle':replay})[1])
            report['stage_'+item['name']]=restored['fingerprint']==replay['fingerprint']
        code, page = request(port, '/')
        report['page'] = code == 200 and '<div id="root"' in page.decode('utf8', 'replace')
        report['index'] = index and code == 200
    except (OSError, ValueError, KeyError, StopIteration,
            urllib.error.URLError, urllib.error.HTTPError) as exc:
        report['error'] = str(exc)
    report['ok'] = all(value for k,value in report.items() if k.startswith('stage_')) and all(report.get(k) for k in
                       ('templates', 'simulate', 'best_response', 'equilibrium', 'mods', 'lint', 'index', 'page', 'seats_replay_v2'))
    return report


def _actor_keys(scenario_yaml):
    import yaml
    return json.dumps(list(yaml.safe_load(scenario_yaml)['actors']))


def check(port):
    # Never create test Mods in the user's library, even for manual --check.
    import tempfile
    from megumi_studio.server import worlds
    with tempfile.TemporaryDirectory() as root:
        original = worlds.WORLDS
        worlds.WORLDS = Path(root)
        try:
            return isolated_check(port)
        finally:
            worlds.WORLDS = original


def isolated_check(port):
    server, thread = start_server(port)
    try:
        report = ({'ok': False, 'error': 'backend did not become healthy', 'port': port}
                  if not wait_for_listener(server, thread) else dict(probe(port), port=port))
    finally:
        stop(server, thread)
    line = json.dumps(report, ensure_ascii=False)
    # GUI builds have no console; persist the gate report for packaging/build.py.
    try:
        (paths.user_data_dir() / 'check_report.json').write_text(line, encoding='utf8')
    except OSError:
        report["ok"] = False
    print(line)
    return 0 if report.get('ok') else 1


def launch(port):
    from megumi_studio.server.app import app
    app.state.desktop = True
    try:
        import webview
    except ImportError:
        print('pywebview is required: install megumi-studio with its desktop dependencies', file=sys.stderr)
        return 1
    server, thread = start_server(port)
    try:
        if not wait_for_listener(server, thread):
            logging.error('Desktop server did not start on port %s (thread alive: %s)',
                          port, thread.is_alive())
            if sys.platform == 'win32':
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None, f'本地服务启动失败（端口 {port}）。请查看日志：\n{paths.log_path()}',
                    WINDOW_TITLE, 0x10)
            return 1
        webview.create_window(WINDOW_TITLE, f'http://127.0.0.1:{port}/',
                              width=WINDOW_SIZE[0], height=WINDOW_SIZE[1],
                              min_size=MIN_SIZE)
        webview.start()
    finally:
        stop(server, thread)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='MEGUMI Studio desktop shell')
    parser.add_argument('--check', action='store_true',
                        help='verify all API endpoints and the static index, then exit')
    parser.add_argument('--port', type=int, default=None)
    args = parser.parse_args(argv)
    port = args.port or free_port()
    return check(port) if args.check else launch(port)


if __name__ == '__main__':
    raise SystemExit(main())
