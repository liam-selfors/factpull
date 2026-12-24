# hotdocs-criterion: sha256:898fa2cdaec1b3400d9e4222e73a2e7e3e46a09b373440a7eca9ebc471e3607c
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


def tool_fact_ledger():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def test_ac_disc2_004_fact_ledger_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fact_ledger = tool_fact_ledger()
    ledger = fact_ledger.Ledger(runs=[], observations=[], events=[])

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert list(field(result, "claims")) == []
    assert list(field(result, "values")) == []
    assert list(field(result, "discrepancies")) == []
    assert list(field(result, "new_events")) == []

    if not isinstance(result, dict):
        assert result == discrepancy_detector.Detection(
            claims=[], values=[], discrepancies=[], new_events=[]
        )

    # The fallback to the tool root does not create a gen directory in r.
    assert not (r / "gen").exists()