"""Frozen-state / development-state path isolation for MEGUMI Studio.

Read-only assets (web/dist, built-in templates) come from ``bundle_root()``;
all writable state (SQLite, imported Mods, log) comes from ``user_data_dir()``.
No path here depends on the current working directory.
"""
import os
from functools import lru_cache
import sys
from pathlib import Path

DEV_ROOT = Path(__file__).resolve().parents[1]


def bundle_root():
    """PyInstaller extraction dir when frozen, repository root in development."""
    if getattr(sys, 'frozen', False):
        base = getattr(sys, '_MEIPASS', None)
        if base:
            return Path(base)
    return DEV_ROOT


@lru_cache(maxsize=1)
def _default_home():
    return Path.home() / '.megumi_studio'


def user_data_dir():
    """Writable per-user state directory; ``MEGUMI_HOME`` overrides the default."""
    override = os.environ.get('MEGUMI_HOME')
    base = Path(override).expanduser() if override else _default_home()
    base.mkdir(parents=True, exist_ok=True)
    return base


def static_dir():
    return bundle_root() / 'web' / 'dist'


def templates_dir():
    return bundle_root() / 'templates'


def worlds_dir():
    path = user_data_dir() / 'worlds'
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path():
    return user_data_dir() / 'megumi.db'


def log_path():
    return user_data_dir() / 'studio.log'

