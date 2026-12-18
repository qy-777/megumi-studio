"""Resolve Studio's installed examples before handing explicit paths to S1."""
from pathlib import Path
import re
from megumi.runtime import loader
from megumi.runtime.documents import parse
from megumi.runtime.files import world_name
from megumi.runtime.loader import compile_docs
from .desktop.paths import templates_dir

ROOT = templates_dir()


def folder_for(world_id):
    if re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{0,31}', str(world_id)):
        builtin = ROOT / world_id
        if builtin.is_dir():
            return loader.folder_for(builtin)
    return loader.folder_for(world_id)


def load(world_id, *, settings=None, overrides=None):
    return loader.load(folder_for(world_id), settings=settings, overrides=overrides)
