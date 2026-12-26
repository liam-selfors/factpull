# hotdocs-criterion: sha256:f4d8fd67aeb60481502cc3bb8a7c175544276c848e38c07c1a7926bae4ea8e2a
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import ledger_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_MISSING = object()


def _tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _claim_identity_path():
    return _tool_root() / "gen" / "claim-identity" / "claim_identity.py"


@pytest.fixture
def restore_claim_identity():
    original = sys.modules.get("claim_identity", _MISSING)
    try:
        yield
    finally:
        if original is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = original


def test_ac_lpipe_008_reuses_loaded_module(tmp_path, monkeypatch, restore_claim_identity):
    path = _claim_identity_path()
    assert path.is_file()
    module = load_module(str(path), "claim_identity")

    calls = []
    original_assign = module.assign

    def wrapped_assign(*args, **kwargs):
        calls.append((args, kwargs))
        return original_assign(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped_assign)

    d = tmp_path / "d"
    d.mkdir()
    # repo_root defaults to "."; make it the empty directory so the tool root is used.
    monkeypatch.chdir(d)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_ac_lpipe_008_replaces_module_with_other_file(tmp_path, monkeypatch, restore_claim_identity):
    stub = types.ModuleType("claim_identity")
    stub.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(stub, "assign")
    sys.modules["claim_identity"] = stub

    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    result = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert field(result, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert loaded.__file__ is not None
    assert Path(loaded.__file__).resolve() == _claim_identity_path().resolve()