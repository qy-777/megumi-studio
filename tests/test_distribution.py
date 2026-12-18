"""Enforce the installed SDK, browser helper, and packaged assets boundary."""
import ast
import hashlib
from importlib import metadata
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import megumi
from megumi_studio import registry

ROOT = Path(__file__).resolve().parents[1]


def test_installed_sdk_matches_release():
    wheel = ROOT / (ROOT / "requirements-sdk.txt").read_text().split()[0]
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert (ROOT / "requirements-sdk.txt").read_text().strip() == f"./vendor/{wheel.name} --hash=sha256:{digest}"
    dist = metadata.distribution("megumi-engine")
    assert dist.version == "1.1.0"
    assert callable(megumi.parse_interventions)
    assert Path(megumi.__file__).resolve() == dist.locate_file("megumi/__init__.py").resolve()
    with ZipFile(wheel) as archive:
        for name in archive.namelist():
            if name.startswith(("megumi/", "megumi_run_tools/")):
                assert dist.locate_file(name).read_bytes() == archive.read(name), name
        assert (ROOT/"megumi_studio/web/action_menu.js").read_bytes() == archive.read("megumi/browser/action_menu.js")


def test_no_sibling_imports():
    for path in (ROOT / "megumi_studio").rglob("*.py"):
        if "node_modules" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text("utf8"))):
            names = []
            if isinstance(node, ast.ImportFrom) and not node.level:
                names.append(node.module)
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            assert not {"apps","tracks","megumi_benchmark","megumi_lab","studio","lab","agent4cuda"} & {
                name.split(".")[0] for name in names
            }, path
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert ast.unparse(node.func) not in ("sys.path.insert", "sys.path.append"), path


def test_installed_desktop_from_unrelated_cwd(tmp_path):
    probe = """
import json
from megumi_studio.desktop.paths import static_dir, templates_dir
from megumi_studio.registry import load
assert (static_dir() / 'index.html').is_file()
names = sorted(p.name for p in templates_dir().iterdir() if p.is_dir())
for name in names:
    load(name)
print(json.dumps(names))
"""
    import json
    installed = subprocess.check_output([sys.executable, "-I", "-c", probe], cwd=tmp_path)
    assert json.loads(installed) == sorted(p.name for p in registry.ROOT.iterdir() if p.is_dir())


def test_mod_authoring_quickstart(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    text = (ROOT / "docs/MOD_AUTHORING.md").read_text("utf8")
    fence = chr(96) * 3
    example = text.split(fence + "yaml\n")[1].split(fence)[0]
    Path("signal_lab.yaml").write_text(example, "utf8")
    exec(text.split(fence + "python\n")[1].split(fence)[0], {})


def test_release_inputs_are_not_vendored():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    tracked = subprocess.check_output(
        ["git", "ls-files", "--", *['vendor', 'megumi_studio/web/action_menu.js', 'tests/fixtures/dual_signal.yaml']], cwd=root, text=True
    )
    assert tracked.splitlines() == []


def test_studio_only_imports_public_sdk_names():
    for path in (ROOT / "megumi_studio").rglob("*.py"):
        if "node_modules" in path.parts:
            continue
        tree = ast.parse(path.read_text("utf8"))
        sdk_names = set()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.ImportFrom, ast.Import)) or getattr(node, "level", 0):
                continue
            for alias in node.names:
                name = f"{node.module}.{alias.name}" if isinstance(node, ast.ImportFrom) else alias.name
                if name.split(".")[0] != "megumi":
                    continue
                assert all(not part.startswith("_") and part != "*" for part in name.split(".")), (path, name)
                sdk_names.add(alias.asname or alias.name.split(".")[0])
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr.startswith("_") and node.attr != "__file__":
                base = node.value
                while isinstance(base, ast.Attribute):
                    base = base.value
                if isinstance(base, ast.Name):
                    assert base.id not in sdk_names, (path, node.lineno, node.attr)
