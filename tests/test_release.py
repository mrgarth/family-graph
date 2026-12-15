"""Release hygiene: export placement, leaks, GoJS not vendored, no local-model leftovers.

The tree and leak checks need private/export/, which exists only in the
private source repo, so they are skipped in the public copy.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "private" / "export" / "export.py"


def _tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    return [p for p in out.stdout.splitlines() if (ROOT / p).exists()]


def _export_module():
    if not EXPORT.exists():
        pytest.skip("private/export is only in the private source repo")
    spec = importlib.util.spec_from_file_location("export_tools", EXPORT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_tracked_file_has_a_place():
    assert _export_module().unplaced() == []


def test_the_export_has_no_private_files_names_or_keys():
    tools = _export_module()
    files = tools.exported_files()
    assert files and not any(f.startswith("private/") for f in files)
    assert tools.leaks(ROOT, files) == []


def test_the_leak_check_catches_a_leak(tmp_path):
    tools = _export_module()
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "x.ttl").write_text("x")
    old_name = "Yu" + "le"  # spelt in two parts so this file passes its own check
    (tmp_path / "notes.md").write_text(f"A note about the {old_name} family.\nkey sk-ant-" + "a" * 30 + "\n")
    problems = tools.leaks(tmp_path)
    assert any("private/" in p for p in problems)
    assert any("real name" in p for p in problems)
    assert any("API key" in p for p in problems)


def test_gojs_is_an_npm_dependency_and_not_vendored():
    package = json.loads((ROOT / "web" / "package.json").read_text())
    assert "gojs" in package["dependencies"]
    vendored = [p for p in _tracked() if "gojs" in p.lower() and not p.startswith("private/")]
    assert vendored == []
    for path in _tracked():
        if path.endswith((".js", ".mjs")) and not path.startswith("private/"):
            assert "Northwoods Software" not in (ROOT / path).read_text(errors="ignore"), path


def test_no_local_model_leftovers():
    for path in _tracked():
        if path.startswith(("private/", "docs/build/")) or path.endswith((".png", ".ged")):
            continue
        text = (ROOT / path).read_text(errors="ignore").lower()
        # Spelt in parts so this file does not match itself.
        for word in ("q" + "wen", "oll" + "ama", "114" + "34"):
            assert word not in text, f"{path} mentions {word}"


def test_no_env_file_is_tracked():
    assert not [p for p in _tracked() if Path(p).name == ".env"]
    assert (ROOT / ".env.example").exists()
