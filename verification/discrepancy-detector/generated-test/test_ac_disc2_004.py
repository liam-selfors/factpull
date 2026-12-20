# hotdocs-criterion: sha256:3ab2e0698362dff0483d1b29e89dcafc37b3efb5bd58270c23a5141e6e2d44e5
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
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def test_ac_disc2_004_falls_back_to_tool_root_fact_ledger(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fact_ledger = _tool_fact_ledger()
    ledger = fact_ledger.Ledger(runs=[], observations=[], events=[])

    result = discrepancy_detector.detect(
        ledger, {}, now="2026-12-09T11:00:00Z", repo_root=str(r)
    )

    assert list(field(result, "claims")) == []
    assert list(field(result, "values")) == []
    assert list(field(result, "discrepancies")) == []
    assert list(field(result, "new_events")) == []

    if hasattr(discrepancy_detector, "Detection"):
        expected = discrepancy_detector.Detection(
            claims=[], values=[], discrepancies=[], new_events=[]
        )
        assert result == expected

    # The temporary repo root stays untouched: no gen directory was required or created.
    assert not (r / "gen").exists()