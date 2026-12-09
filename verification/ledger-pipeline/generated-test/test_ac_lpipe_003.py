# hotdocs-criterion: sha256:cf403ed7c3bf5236d2bc73a0ce0667716238f442afaa09289e5820b4a5a970f7
import dataclasses
import importlib.util
import os
import sys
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


def tool_root():
    gen = next(
        p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def module_path(root, slug):
    module_name = slug.replace("-", "_")
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def shared_module(path, module_name):
    # Per dependency loading, a module already in sys.modules under its
    # module name whose __file__ resolves to the same file is the shared copy.
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == Path(path).resolve():
            return existing
    return load_module(str(path), module_name)


def test_ac_lpipe_003_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(r) == []
    assert os.listdir(d) == []

    ledger_dir = str(d / "led")

    first = ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=ledger_dir,
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    root = tool_root()
    fp_records = shared_module(module_path(root, "fp-records"), "fp_records")
    assert isinstance(field(first, "model"), fp_records.LogicalModel)

    second = ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=ledger_dir,
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )

    assert (second == first) is True
    altered = dataclasses.replace(first, open=1)
    assert (second != altered) is True

    ledger_modeler = shared_module(
        module_path(root, "ledger-modeler"), "ledger_modeler"
    )
    assert ledger_pipeline.LEDGER_TABLES == ledger_modeler.FIXED