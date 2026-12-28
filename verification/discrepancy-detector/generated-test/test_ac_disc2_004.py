# hotdocs-criterion: sha256:dce23b25ea2f6d7447b2f82850dea6e3282d2f1f152ca47d62f0af47b0f64da0
"""AC-DISC2-004: detect loads fact-ledger from the tool root when repo_root has no gen directory."""

import importlib.util
import os
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_fact_ledger():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def test_detect_falls_back_to_tool_root_for_fact_ledger(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    # Keep the working directory away from any gen directory too.
    monkeypatch.chdir(r)

    fact_ledger = _tool_fact_ledger()
    empty_dir = tmp_path / "empty-ledger"
    empty_dir.mkdir()
    ledger = fact_ledger.read(str(empty_dir))
    assert field(ledger, "runs") == []
    assert field(ledger, "observations") == []
    assert field(ledger, "events") == []

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert list(field(result, "claims")) == []
    assert list(field(result, "values")) == []
    assert list(field(result, "discrepancies")) == []
    assert list(field(result, "new_events")) == []

    # The repo root was not given a gen directory by the call.
    assert not (r / "gen").exists()