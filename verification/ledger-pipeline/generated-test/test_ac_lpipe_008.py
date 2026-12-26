# hotdocs-criterion: sha256:73d2ad7a94ff2e151312367e9b1a2cceb4d25ec446de241450d3c2f1d5e0e86f
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def tool_claim_identity_path():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return (gen / "claim-identity" / "claim_identity.py").resolve()


@pytest.fixture
def restore_claim_identity():
    missing = object()
    saved = sys.modules.get("claim_identity", missing)
    try:
        yield
    finally:
        if saved is missing:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved


def test_existing_module_is_reused(tmp_path, monkeypatch, restore_claim_identity):
    path = tool_claim_identity_path()
    assert path.is_file()
    module = load_module(str(path), "claim_identity")

    calls = []
    original = module.assign

    def wrapped(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped)

    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_stale_module_is_replaced_from_tool_root(tmp_path, monkeypatch, restore_claim_identity):
    path = tool_claim_identity_path()
    assert path.is_file()

    stale = types.ModuleType("claim_identity")
    stale.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(stale, "assign")
    sys.modules["claim_identity"] = stale

    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    build = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert getattr(loaded, "__file__", None) is not None
    assert Path(os.path.realpath(loaded.__file__)).resolve() == path