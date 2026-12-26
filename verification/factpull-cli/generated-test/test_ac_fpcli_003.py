# hotdocs-criterion: sha256:4baa7dcf37a9bf4161c7d9b3504bef50adc01379298c40a2b7da8821653c3a9c
"""AC-FPCLI-003: version() reads pyproject.toml, else installed dist, else 0+unknown."""

import importlib.metadata
import importlib.util
import itertools
import shutil
import sys
from pathlib import Path
from unittest import mock

import factpull_cli


_counter = itertools.count()


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _make_copy(tmp_path):
    root = tmp_path / "root"
    target_dir = root / "gen" / "factpull-cli"
    target_dir.mkdir(parents=True)
    target = target_dir / "factpull_cli.py"
    shutil.copyfile(Path(factpull_cli.__file__).resolve(), target)
    return root, target


def _load_copy(target):
    name = "factpull_cli_copy_ac003_" + str(next(_counter))
    return load_module(str(target), name)


def _write_pyproject(root, name, version):
    text = (
        "[project]\n"
        + "name = " + repr(name) + "\n"
        + "version = " + repr(version) + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def _fake_version_found(dist_name):
    if dist_name == "factpull":
        return "4.5.6"
    raise importlib.metadata.PackageNotFoundError(dist_name)


def _fake_version_missing(dist_name):
    raise importlib.metadata.PackageNotFoundError(dist_name)


def _call_version(target, fake):
    with mock.patch("importlib.metadata.version", side_effect=fake):
        module = _load_copy(target)
        return module.version()


def test_version_from_source_checkout_pyproject(tmp_path):
    root, target = _make_copy(tmp_path)
    _write_pyproject(root, "factpull", "9.8.7a1")
    # Installed distribution reports something else: pyproject must win.
    assert _call_version(target, _fake_version_found) == "9.8.7a1"


def test_version_falls_back_to_installed_when_pyproject_names_other(tmp_path):
    root, target = _make_copy(tmp_path)
    _write_pyproject(root, "factpull", "9.8.7a1")
    _write_pyproject(root, "other", "1.2.3")
    assert _call_version(target, _fake_version_found) == "4.5.6"


def test_version_unknown_when_no_pyproject_and_not_installed(tmp_path):
    root, target = _make_copy(tmp_path)
    _write_pyproject(root, "factpull", "9.8.7a1")
    (root / "pyproject.toml").unlink()
    assert not (root / "pyproject.toml").exists()
    assert _call_version(target, _fake_version_missing) == "0+unknown"


def test_version_invalid_pyproject_counts_as_absent(tmp_path):
    root, target = _make_copy(tmp_path)
    (root / "pyproject.toml").write_text("not [valid toml", encoding="utf-8")
    assert _call_version(target, _fake_version_found) == "4.5.6"