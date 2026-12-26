# hotdocs-criterion: sha256:290fb66664e4318c2affd13f4441d2a1de9171861d7d676af4c340f28b7e887e
"""AC-FPCLI-003: version() reads pyproject.toml of a source checkout, else the
installed distribution, else returns 0+unknown."""

import importlib.metadata
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

import factpull_cli


MODULE_NAME = "factpull_cli_copy_ac_fpcli_003"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def copy_env(tmp_path):
    root = tmp_path / "root"
    target_dir = root / "gen" / "factpull-cli"
    target_dir.mkdir(parents=True)
    target = target_dir / "factpull_cli.py"
    shutil.copyfile(Path(factpull_cli.__file__).resolve(), target)
    previous = sys.modules.get(MODULE_NAME)
    module = load_module(str(target), MODULE_NAME)
    try:
        yield root, module
    finally:
        if previous is None:
            sys.modules.pop(MODULE_NAME, None)
        else:
            sys.modules[MODULE_NAME] = previous


def write_pyproject(root, name, version):
    text = (
        "[project]\n"
        + "name = " + '"' + name + '"' + "\n"
        + "version = " + '"' + version + '"' + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def patch_metadata_version(monkeypatch, module, fake):
    original = importlib.metadata.version
    monkeypatch.setattr(importlib.metadata, "version", fake)
    # Also cover a module that bound the function by name at import time.
    for attr_name, value in list(vars(module).items()):
        if value is original:
            monkeypatch.setattr(module, attr_name, fake)


def call_version(module):
    clear = getattr(module.version, "cache_clear", None)
    if callable(clear):
        clear()
    return module.version()


def fake_returning_456(name):
    if name == "factpull":
        return "4.5.6"
    raise importlib.metadata.PackageNotFoundError(name)


def fake_not_found(name):
    raise importlib.metadata.PackageNotFoundError(name)


def test_version_from_source_checkout_pyproject(copy_env, monkeypatch):
    root, module = copy_env
    write_pyproject(root, "factpull", "9.8.7a1")
    patch_metadata_version(monkeypatch, module, fake_returning_456)
    assert call_version(module) == "9.8.7a1"


def test_version_falls_back_to_installed_when_name_differs(copy_env, monkeypatch):
    root, module = copy_env
    write_pyproject(root, "other", "1.2.3")
    patch_metadata_version(monkeypatch, module, fake_returning_456)
    assert call_version(module) == "4.5.6"


def test_version_unknown_without_pyproject_or_distribution(copy_env, monkeypatch):
    root, module = copy_env
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        pyproject.unlink()
    patch_metadata_version(monkeypatch, module, fake_not_found)
    assert call_version(module) == "0+unknown"


def test_version_invalid_pyproject_counts_as_absent(copy_env, monkeypatch):
    root, module = copy_env
    (root / "pyproject.toml").write_text("not [valid toml", encoding="utf-8")
    patch_metadata_version(monkeypatch, module, fake_returning_456)
    assert call_version(module) == "4.5.6"


def test_same_copy_through_all_scenarios(copy_env, monkeypatch):
    root, module = copy_env
    pyproject = root / "pyproject.toml"

    write_pyproject(root, "factpull", "9.8.7a1")
    assert call_version(module) == "9.8.7a1"

    write_pyproject(root, "other", "1.2.3")
    with monkeypatch.context() as m:
        patch_metadata_version(m, module, fake_returning_456)
        assert call_version(module) == "4.5.6"

    pyproject.unlink()
    with monkeypatch.context() as m:
        patch_metadata_version(m, module, fake_not_found)
        assert call_version(module) == "0+unknown"

    pyproject.write_text("not [valid toml", encoding="utf-8")
    with monkeypatch.context() as m:
        patch_metadata_version(m, module, fake_returning_456)
        assert call_version(module) == "4.5.6"