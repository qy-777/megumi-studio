"""Isolate save slots, credentials and imported Mods before any API module imports."""
import os
import tempfile

_profile = tempfile.TemporaryDirectory(prefix="studio-tests-", ignore_cleanup_errors=True)
os.environ["MEGUMI_HOME"] = _profile.name
