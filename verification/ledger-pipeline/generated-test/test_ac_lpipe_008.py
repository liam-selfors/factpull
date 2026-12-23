# hotdocs-criterion: sha256:c29ba97b89da11aacd787493be9b4d81c9f2bcc3112e7b43f945a2306981e314
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

import ledger_pipeline


_MISSING = object()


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


@pytest.fixture
def empty_dir(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    # The default repo_root "." then has no gen directory, so dependencies
    # come from the tool root.
    monkeypatch.chdir(d)
    return d


def _call(d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
    )


def test_loaded_claim_identity_is_reused(restore_claim_identity, empty_dir, tmp_path, monkeypatch):
    path = claim_identity_path()
    assert path.is_file(), str(path)
    module = load_module(str(path), "claim_identity")

    log = tmp_path / "assign_calls.log"
    original = module.assign

    def wrapped(*args, **kwargs):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kwargs": sorted(kwargs)}) + "\n")
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "assign", wrapped)

    _call(empty_dir)

    lines = [ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()] if log.exists() else []
    assert len(lines) == 1
    assert sys.modules["claim_identity"] is module


def test_foreign_claim_identity_is_replaced_from_tool_root(restore_claim_identity, empty_dir):
    stub = types.ModuleType("claim_identity")
    stub.__file__ = "/no/such/claim_identity.py"
    sys.modules["claim_identity"] = stub

    build = _call(empty_dir)

    assert field(build, "open") == 0
    loaded = sys.modules["claim_identity"]
    assert getattr(loaded, "__file__", None) is not None
    assert Path(loaded.__file__).resolve() == claim_identity_path().resolve()