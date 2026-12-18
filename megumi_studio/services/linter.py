"""Public entry point for the pure-CPU world linter.

The implementation lives in :mod:`schemas.lint` and uses only NumPy; this
module keeps the `schemas/linter.py` name used by the desktop packaging spec
and by external Mod validators.
"""
from .lint import lint

__all__ = ['lint']
