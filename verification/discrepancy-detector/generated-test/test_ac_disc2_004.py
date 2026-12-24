# hotdocs-criterion: sha256:f44d9fce7d0dedd71df30b0c4ad519c0bc67c5e86d4829ee828317dae1f669cd
"""AC-DISC2-004: detect falls back to the tool root for fact-ledger when
repo_root has no gen directory."""

import importlib.util
import os
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_gen_dir():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_tool_fact_ledger():
    base = _tool_gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def test_detect_loads_fact_ledger_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    fact_ledger = _load_tool_fact_ledger()
    empty_ledger_dir = tmp_path / "ledger"
    ledger = fact_ledger.read(str(empty_ledger_dir))
    assert list(field(ledger, "runs")) == []
    assert list(field(ledger, "observations")) == []
    assert list(field(ledger, "events")) == []

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert type(result).__name__ == "Detection"
    assert list(field(result, "claims")) == []
    assert list(field(result, "values")) == []
    assert list(field(result, "discrepancies")) == []
    assert list(field(result, "new_events")) == []

    expected = discrepancy_detector.Detection(
        claims=[], values=[], discrepancies=[], new_events=[]
    )
    assert result == expected

    # The fallback must not create a gen directory under repo_root.
    assert not (r / "gen").exists()