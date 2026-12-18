# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for MEGUMI Studio (GUI, no console, pure CPU kernel)."""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent

# Read-only assets that the frozen app resolves through desktop/paths.py.
datas = [
    (str(ROOT / 'web' / 'dist'), 'web/dist'),
    *((str(path), str(path.parent.relative_to(ROOT)))
      for path in (ROOT / 'templates').rglob('*')
      if path.is_file() and '__pycache__' not in path.parts),
]

# Python packages of the shell, API and engine are collected explicitly.
hiddenimports = [
    'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on',
    'webview', 'yaml', 'numpy', 'sqlite3', 'logging.config',
] + collect_submodules('uvicorn') + collect_submodules('megumi_studio.server') \
  + collect_submodules('megumi') + collect_submodules('megumi_studio.desktop')

excludes = [
    'torch', 'torchvision', 'torchaudio', 'cuda', 'nvidia', 'scipy',
    'matplotlib', 'IPython', 'pytest', 'tkinter', 'PyQt5', 'PySide2',
]

a = Analysis(
    [str(ROOT / 'desktop' / 'app.py')],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

single_file = sys.platform == 'win32'
exe = EXE(
    pyz, a.scripts, *([a.binaries, a.datas, []] if single_file else [[]]),
    exclude_binaries=not single_file,
    name='MEGUMI-Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
if not single_file:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='MEGUMI-Studio')

if sys.platform == 'darwin':
    app = BUNDLE(coll, name='MEGUMI-Studio.app', icon=None,
                 bundle_identifier='cn.megumi.studio')
