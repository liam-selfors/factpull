# hotdocs-criterion: sha256:58e21dcec43b763e7412c98f9a7f5b388868371c1c5533111df44ff7d16bde80
"""AC-LPIPE-008: record_and_detect loads claim-identity through dependency
loading, reusing a sys.modules entry for the same file and replacing one
whose __file__ is a different file, falling back to the tool root when
repo_root has no gen directory (R-LPIPE-003)."""

import importlib.util
import sys
import types
from pathlib import Path

import ledger_pipeline


NOW = "2026-12-09T11:00:00Z"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def claim_identity_path():
    return tool_root() / "gen" / "claim-identity" / "claim_identity.py"


def test_existing_module_for_same_file_is_reused(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    # repo_root defaults to the current working directory: make it the
    # empty directory d, so dependencies come from the tool root.
    monkeypatch.chdir(d)
    # Restore whatever sys.modules held under this name after the test.
    monkeypatch.delitem(sys.modules, "claim_identity", raising=False)

    path = claim_identity_path()
    assert path.is_file()
    module = load_module(str(path), "claim_identity")

    calls = []
    original = module.assign

    def wrapped(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now=NOW
    )

    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_module_for_other_file_is_replaced_from_tool_root(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    fake = types.ModuleType("claim_identity")
    fake.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(fake, "assign")
    # setitem restores the previous entry (or removes it) after the test.
    monkeypatch.setitem(sys.modules, "claim_identity", fake)

    build = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now=NOW
    )

    assert field(build, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert Path(loaded.__file__).resolve() == claim_identity_path().resolve()