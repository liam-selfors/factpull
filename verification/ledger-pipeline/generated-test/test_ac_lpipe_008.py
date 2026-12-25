# hotdocs-criterion: sha256:f276bc215fde4e2ca404cbb54c013bf127e805f97a80c66c937bfe5f2945db54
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
    return _tool_root() / "gen" / "claim-identity" / "claim_identity.py"


def test_existing_sys_modules_entry_is_reused(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    # Run from an empty directory so repo_root "." has no gen directory
    # and dependencies fall back to the tool root.
    monkeypatch.chdir(d)

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        module = load_module(str(_claim_identity_path()), "claim_identity")
        original = module.assign
        calls = []

        def wrapped(*args, **kwargs):
            calls.append((args, kwargs))
            return original(*args, **kwargs)

        monkeypatch.setattr(module, "assign", wrapped)

        ledger_pipeline.record_and_detect(
            [],
            {},
            ledger_dir=str(d / "led"),
            model_name=None,
            now="2026-12-09T11:00:00Z",
        )

        assert len(calls) == 1
        assert sys.modules["claim_identity"] is module
    finally:
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved


def test_stale_sys_modules_entry_is_replaced(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    monkeypatch.chdir(d)

    saved = sys.modules.get("claim_identity", _MISSING)
    try:
        stub = types.ModuleType("claim_identity")
        stub.__file__ = "/no/such/claim_identity.py"
        assert not hasattr(stub, "assign")
        sys.modules["claim_identity"] = stub

        build = ledger_pipeline.record_and_detect(
            [],
            {},
            ledger_dir=str(d / "led"),
            model_name=None,
            now="2026-12-09T11:00:00Z",
        )

        assert field(build, "open") == 0
        loaded = sys.modules["claim_identity"]
        assert Path(loaded.__file__).resolve() == _claim_identity_path().resolve()
    finally:
        if saved is _MISSING:
            sys.modules.pop("claim_identity", None)
        else:
            sys.modules["claim_identity"] = saved