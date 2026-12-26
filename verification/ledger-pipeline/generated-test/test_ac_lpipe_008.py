# hotdocs-criterion: sha256:f65ca25e611e43007e6969a86900f80b21a1dc0c65cc9ccdd123c05549218860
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


_MISSING = object()


def _tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _claim_identity_path():
    return (_tool_root() / "gen" / "claim-identity" / "claim_identity.py").resolve()


def test_existing_module_with_same_file_is_used(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    log = tmp_path / "assign_calls.log"
    monkeypatch.chdir(d)

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        module = load_module(str(_claim_identity_path()), "claim_identity")
        original = module.assign

        def wrapped(*args, **kwargs):
            with open(str(log), "a", encoding="utf-8") as fh:
                fh.write("assign\n")
            return original(*args, **kwargs)

        monkeypatch.setattr(module, "assign", wrapped)

        ledger_pipeline.record_and_detect(
            [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
        )

        calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        assert calls == ["assign"]
        assert sys.modules["claim_identity"] is module
    finally:
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved


def test_stale_module_with_other_file_is_replaced(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        stale = types.ModuleType("claim_identity")
        stale.__file__ = "/no/such/claim_identity.py"
        sys.modules["claim_identity"] = stale

        result = ledger_pipeline.record_and_detect(
            [], {}, ledger_dir=str(d / "led"), model_name=None, now="2026-12-09T11:00:00Z"
        )

        assert field(result, "open") == 0
        loaded = sys.modules["claim_identity"]
        assert Path(loaded.__file__).resolve() == _claim_identity_path()
    finally:
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved