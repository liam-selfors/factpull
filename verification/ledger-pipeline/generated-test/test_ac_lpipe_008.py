# hotdocs-criterion: sha256:df7a8c786aee9c34621462ae2a1d2522ba2638cb554a20e2d4df04696a887876
import importlib.util
import os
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


_MISSING = object()


def _tool_claim_identity_path():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen / "claim-identity" / "claim_identity.py"


def _call(d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
    )


def test_loaded_claim_identity_is_reused_and_its_assign_called_once(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    # repo_root defaults to "."; an empty working directory has no gen, so the tool root is used.
    monkeypatch.chdir(d)
    log_path = tmp_path / "assign_calls.log"

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        path = _tool_claim_identity_path()
        assert path.is_file()
        module = load_module(str(path), "claim_identity")
        original = module.assign

        def recording_assign(*args, **kwargs):
            with open(str(log_path), "a", encoding="utf-8") as fh:
                fh.write("call\n")
            return original(*args, **kwargs)

        monkeypatch.setattr(module, "assign", recording_assign)

        _call(d)

        calls = log_path.read_text(encoding="utf-8").splitlines() if log_path.exists() else []
        assert calls == ["call"]
        assert sys.modules["claim_identity"] is module
    finally:
        monkeypatch.undo()
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved


def test_stale_claim_identity_entry_is_replaced_by_tool_root_copy(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        stale = types.ModuleType("claim_identity")
        stale.__file__ = "/no/such/claim_identity.py"
        assert not hasattr(stale, "assign")
        sys.modules["claim_identity"] = stale

        result = _call(d)

        assert field(result, "open") == 0
        loaded = sys.modules["claim_identity"]
        assert loaded.__file__ is not None
        assert Path(loaded.__file__).resolve() == _tool_claim_identity_path().resolve()
    finally:
        monkeypatch.undo()
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved