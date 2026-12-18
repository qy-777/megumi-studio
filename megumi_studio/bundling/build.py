#!/usr/bin/env python3
"""Cross-platform one-shot builder for MEGUMI Studio.

1. npm ci && npm run build in web/
2. pyinstaller --noconfirm --clean bundling/megumi_studio.spec
3. run the frozen binary with --check under a temporary MEGUMI_HOME
4. archive to run-local artifacts/MEGUMI-Studio-<os>-<arch>.zip (or .tar.gz on Linux)
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
from megumi_run_tools import new_run
SPEC = ROOT / 'bundling' / 'megumi_studio.spec'
FORBIDDEN = ('torch', 'cuda', 'nvidia', 'scipy')


def run(cmd, cwd=ROOT, shell=False, env=None):
    print('>', cmd if shell else ' '.join(map(str, cmd)), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True, shell=shell, env=env)


def tag():
    systems = {'Windows': 'windows', 'Darwin': 'macos', 'Linux': 'linux'}
    machine = platform.machine().lower()
    arches = {'amd64': 'x86_64', 'x86_64': 'x86_64',
              'arm64': 'arm64', 'aarch64': 'arm64'}
    return systems.get(platform.system(), platform.system().lower()), arches.get(machine, machine)


def find_binary():
    candidates = [
        DIST / 'MEGUMI-Studio.exe',
        DIST / 'MEGUMI-Studio.app' / 'Contents' / 'MacOS' / 'MEGUMI-Studio',
        DIST / 'MEGUMI-Studio' / 'MEGUMI-Studio',
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise SystemExit('frozen executable not found under dist/')


def check_binary(binary):
    """Run the five-endpoint --check gate with an isolated user data dir."""
    with tempfile.TemporaryDirectory(prefix='megumi-home-') as home:
        env = os.environ.copy()
        env['MEGUMI_HOME'] = home
        print('>', binary, '--check', flush=True)
        proc = subprocess.run([str(binary), '--check'], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=420)
        report_file = Path(home) / 'check_report.json'
        text = proc.stdout.strip()
        if report_file.is_file():
            text = report_file.read_text(encoding='utf8').strip()
        report = json.loads(text.splitlines()[-1]) if text else {}
        gates = ('templates', 'simulate', 'best_response', 'equilibrium', 'mods', 'lint', 'index', 'page')
        ok = (proc.returncode == 0 and report.get('ok')
              and all(report.get(k) for k in gates))
        print('binary --check:', json.dumps(report, ensure_ascii=False), flush=True)
        if proc.stderr.strip():
            print('stderr:', proc.stderr.strip()[:600], flush=True)
        if not ok:
            raise SystemExit('frozen binary --check FAILED')
        return report


def residue(folder):
    # numpy ships its own OpenBLAS DLL named libscipy_openblas64_*.dll from the
    # scipy-openblas64 wheel; that is not the scipy package itself.
    return sorted({p.name for p in folder.rglob('*')
                   if p.is_file() and any(word in p.name.lower() for word in FORBIDDEN)
                   and not p.name.lower().startswith('libscipy_openblas')})


def archive(os_name, arch, source):
    RELEASE.mkdir(parents=True, exist_ok=True)
    stem = RELEASE / f'MEGUMI-Studio-{os_name}-{arch}'
    kind, suffix = ('gztar', '.tar.gz') if os_name == 'linux' else ('zip', '.zip')
    made = shutil.make_archive(str(stem), kind, root_dir=DIST, base_dir=source.name)
    return Path(made)


def main(argv=None):
    global DIST, RELEASE
    prior = os.environ.get("MEGUMI_BUILD_RUN")
    if prior:
        folder = Path(prior).resolve(strict=True)
    else:
        folder = new_run('studio')
    DIST = folder / 'cache' / 'dist'
    RELEASE = folder / 'artifacts'
    print('Build directory:', folder, flush=True)
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf8') as output:
            print('release=' + RELEASE.as_posix(), file=output)
    argv = sys.argv[1:] if argv is None else argv
    reuse = '--reuse' in argv
    os_name, arch = tag()
    print(f'== MEGUMI Studio build: {os_name}-{arch} ==', flush=True)
    if not reuse:
        run('npm ci --no-audit --no-fund && npm run build', cwd=WEB, shell=True)
        run([sys.executable, '-I', '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', str(DIST), '--workpath', str(folder/'cache'/'build'), str(SPEC)])
    else:
        print('> reuse existing dist/ bundle (skip npm + PyInstaller)', flush=True)
    binary = find_binary()
    report = check_binary(binary)
    if os_name == 'windows':
        RELEASE.mkdir(parents=True, exist_ok=True)
        source = binary
        size = binary.stat().st_size
        from PyInstaller.archive.readers import CArchiveReader
        entries = CArchiveReader(str(binary)).toc
        bad = [name for name in entries if any(part.startswith(FORBIDDEN)
               for part in Path(name.lower()).parts)]
        binary = Path(shutil.copy2(binary, RELEASE / binary.name))
    else:
        source = DIST / 'MEGUMI-Studio.app'
        if not source.is_dir():
            source = DIST / 'MEGUMI-Studio'
        bad = residue(source)
        size = sum(p.stat().st_size for p in source.rglob('*') if p.is_file())
    made = archive(os_name, arch, source)
    summary = dict(platform=f'{os_name}-{arch}', executable=str(binary),
                   bundle=str(source), bundle_mb=round(size / 1048576, 2),
                   archive=str(made), archive_mb=round(made.stat().st_size / 1048576, 2),
                   forbidden_residue=bad, check=report)
    RELEASE.mkdir(parents=True, exist_ok=True)
    (RELEASE / 'build_report.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    if bad:
        raise SystemExit('forbidden torch/cuda/scipy residue in bundle')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
