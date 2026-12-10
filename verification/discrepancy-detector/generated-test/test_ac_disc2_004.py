# hotdocs-criterion: sha256:e4a00bc5ad680ccccf260126a5674d58c53fd11da09ab233932fdf2fa521004c
import importlib.util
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
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def test_ac_disc2_004_loads_fact_ledger_from_tool_root(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fact_ledger = _tool_fact_ledger()
    ledger_dir = tmp_path / "ledger"
    ledger = fact_ledger.read(str(ledger_dir))
    assert field(ledger, "runs") == []
    assert field(ledger, "observations") == []
    assert field(ledger, "events") == []

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert field(result, "claims") == []
    assert field(result, "values") == []
    assert field(result, "discrepancies") == []
    assert field(result, "new_events") == []

    expected = discrepancy_detector.Detection(
        claims=[], values=[], discrepancies=[], new_events=[]
    )
    assert result == expected

    assert not (r / "gen").exists()