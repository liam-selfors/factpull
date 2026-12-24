# hotdocs-criterion: sha256:169db9a7932262105cc2e21b07b0c3dec0361e95e4d9e3c3d858de611b8db78b
import importlib.util
import os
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


def tool_claim_identity_path():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return (gen / "claim-identity" / "claim_identity.py").resolve()


_MISSING = object()


@pytest.fixture
def restore_claim_identity():
    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        yield
    finally:
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved


def test_registered_claim_identity_module_is_reused(tmp_path, monkeypatch, restore_claim_identity):
    path = tool_claim_identity_path()
    assert path.is_file()

    module = load_module(str(path), "claim_identity")
    original_assign = module.assign
    log = tmp_path / "assign_calls.log"

    def wrapped_assign(*args, **kwargs):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("call\n")
        return original_assign(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped_assign)

    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_stale_claim_identity_module_is_replaced_from_tool_root(tmp_path, monkeypatch, restore_claim_identity):
    path = tool_claim_identity_path()
    assert path.is_file()

    fake = types.ModuleType("claim_identity")
    fake.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(fake, "assign")
    sys.modules["claim_identity"] = fake

    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    result = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert field(result, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert Path(os.path.realpath(loaded.__file__)) == Path(os.path.realpath(str(path)))