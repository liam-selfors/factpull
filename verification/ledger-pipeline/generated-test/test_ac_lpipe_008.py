# hotdocs-criterion: sha256:500a57a06b17c03c20f344ea9f4f313294a6c8f7a57a5da3c31c57848eeb1c9c
import importlib.util
import sys
import types
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_claim_identity_path():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen / "claim-identity" / "claim_identity.py"


def test_preloaded_claim_identity_module_is_reused(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)
    # Records the prior state of sys.modules["claim_identity"] so it is restored after the test.
    monkeypatch.delitem(sys.modules, "claim_identity", raising=False)

    path = _tool_claim_identity_path()
    assert path.is_file()
    module = load_module(str(path), "claim_identity")

    calls = []
    original = module.assign

    def wrapped(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_stale_claim_identity_module_is_replaced(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)
    monkeypatch.delitem(sys.modules, "claim_identity", raising=False)

    stale = types.ModuleType("claim_identity")
    stale.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(stale, "assign")
    sys.modules["claim_identity"] = stale

    build = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert Path(loaded.__file__).resolve() == _tool_claim_identity_path().resolve()