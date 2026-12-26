# hotdocs-criterion: sha256:d6c05d84724087478f17cf90a002226acd2bcc4a9b2687a214b45309d39cb5ab
import importlib.util
import sys
import types
from pathlib import Path

import ledger_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _claim_identity_path():
    return _tool_root() / "gen" / "claim-identity" / "claim_identity.py"


def test_existing_sys_modules_claim_identity_is_reused(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    # Record the original sys.modules entry (or its absence) so it is restored after the test.
    monkeypatch.setitem(sys.modules, "claim_identity", types.ModuleType("claim_identity_placeholder"))
    module = load_module(str(_claim_identity_path()), "claim_identity")
    assert sys.modules["claim_identity"] is module

    calls = []
    original_assign = module.assign

    def wrapped_assign(*args, **kwargs):
        calls.append((args, kwargs))
        return original_assign(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped_assign)

    ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert len(calls) == 1
    assert sys.modules["claim_identity"] is module


def test_stale_sys_modules_claim_identity_falls_back_to_tool_root(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    stale = types.ModuleType("claim_identity")
    stale.__file__ = "/no/such/claim_identity.py"
    assert not hasattr(stale, "assign")
    monkeypatch.setitem(sys.modules, "claim_identity", stale)

    build = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
    )

    assert field(build, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert Path(loaded.__file__).resolve() == _claim_identity_path().resolve()