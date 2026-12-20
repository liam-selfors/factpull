# hotdocs-criterion: sha256:12a3d9bcedf91b8f879f0abb3bed868b6246abb08bb105495b2e1e427ca044d9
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


def _tool_fact_ledger():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(resolved):
            return existing
    return load_module(resolved, "fact_ledger")


def test_ac_disc2_004_falls_back_to_tool_root_fact_ledger(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fact_ledger = _tool_fact_ledger()
    empty_ledger_dir = tmp_path / "ledger"
    empty_ledger_dir.mkdir()
    ledger = fact_ledger.read(str(empty_ledger_dir))
    assert field(ledger, "runs") == []
    assert field(ledger, "observations") == []
    assert field(ledger, "events") == []

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert type(result).__name__ == "Detection"
    assert field(result, "claims") == []
    assert field(result, "values") == []
    assert field(result, "discrepancies") == []
    assert field(result, "new_events") == []

    # The repo root must not have been populated with a gen directory.
    assert not (r / "gen").exists()