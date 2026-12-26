# hotdocs-criterion: sha256:c610167aa681c4f10842b02dafc15f812575d8cac34b49d521c466a4e8d09ab0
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
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def test_ac_disc2_004_fact_ledger_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(r) == []

    fact_ledger = _tool_fact_ledger()
    ledger_dir = tmp_path / "ledger"
    ledger = fact_ledger.read(str(ledger_dir))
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

    detection_cls = getattr(discrepancy_detector, "Detection", None)
    if detection_cls is not None:
        assert result == detection_cls(claims=[], values=[], discrepancies=[], new_events=[])

    # The repo root stays untouched: no gen directory was required or created.
    assert not (r / "gen").exists()