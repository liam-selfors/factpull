# hotdocs-criterion: sha256:7df480026743d9a49d12c25b3c8a02bdc86ee0b977b31d2640edb15e3c22903c
"""AC-FPCLI-003: version() reads pyproject.toml, else the installed
distribution, else 0+unknown (R-FPCLI-003)."""

import importlib.metadata
import importlib.util
import shutil
import sys
from pathlib import Path

import factpull_cli


COPY_MODULE_NAME = "factpull_cli_ac_fpcli_003_copy"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def write_pyproject(root, name, version):
    text = (
        "[project]\n"
        + "name = " + repr(name) + "\n"
        + "version = " + repr(version) + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def patch_metadata_version(monkeypatch, module, original, fake):
    """Patch importlib.metadata.version, plus any direct reference to the
    original function the copy may hold, so the fake is reached however the
    copy calls it."""
    monkeypatch.setattr(importlib.metadata, "version", fake)
    for attr_name, attr_value in list(vars(module).items()):
        if attr_value is original:
            monkeypatch.setattr(module, attr_name, fake)


def fake_returning(value):
    def fake_version(distribution_name):
        if distribution_name == "factpull":
            return value
        raise importlib.metadata.PackageNotFoundError(distribution_name)

    return fake_version


def fake_not_found(distribution_name):
    raise importlib.metadata.PackageNotFoundError(distribution_name)


def test_version_resolution_order(tmp_path, monkeypatch):
    original_version = importlib.metadata.version

    root = tmp_path / "root"
    copy_dir = root / "gen" / "factpull-cli"
    copy_dir.mkdir(parents=True)
    copy_path = copy_dir / "factpull_cli.py"
    shutil.copyfile(Path(factpull_cli.__file__).resolve(), copy_path)

    write_pyproject(root, "factpull", "9.8.7a1")

    previous = sys.modules.get(COPY_MODULE_NAME)
    try:
        copy = load_module(str(copy_path), COPY_MODULE_NAME)

        # Scenario 1: pyproject.toml naming factpull wins, even over an
        # installed distribution.
        with monkeypatch.context() as m:
            patch_metadata_version(
                m, copy, original_version, fake_returning("4.5.6")
            )
            assert copy.version() == "9.8.7a1"

        # Scenario 2: pyproject.toml names another project -> installed
        # distribution.
        write_pyproject(root, "other", "1.2.3")
        with monkeypatch.context() as m:
            patch_metadata_version(
                m, copy, original_version, fake_returning("4.5.6")
            )
            assert copy.version() == "4.5.6"

        # Scenario 3: no pyproject.toml and no installed distribution.
        (root / "pyproject.toml").unlink()
        with monkeypatch.context() as m:
            patch_metadata_version(m, copy, original_version, fake_not_found)
            assert copy.version() == "0+unknown"

        # Scenario 4: an unparseable pyproject.toml counts as absent.
        (root / "pyproject.toml").write_text(
            "not [valid toml", encoding="utf-8"
        )
        with monkeypatch.context() as m:
            patch_metadata_version(
                m, copy, original_version, fake_returning("4.5.6")
            )
            assert copy.version() == "4.5.6"
    finally:
        if previous is None:
            sys.modules.pop(COPY_MODULE_NAME, None)
        else:
            sys.modules[COPY_MODULE_NAME] = previous