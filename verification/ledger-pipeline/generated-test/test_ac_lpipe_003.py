# hotdocs-criterion: sha256:a9b9d22a459d6f8badbf07c7c73cd68a8061b96bc5af45416b6a9d243ed5578d
import dataclasses
import importlib.util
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
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def get_tool_module(slug):
    module_name = slug.replace("-", "_")
    path = (tool_root() / "gen" / slug / (module_name + ".py")).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def call_pipeline(r, d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )


def test_ac_lpipe_003(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []
    assert list(d.iterdir()) == []

    first = call_pipeline(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    fp_records = get_tool_module("fp-records")
    assert isinstance(field(first, "model"), fp_records.LogicalModel)

    second = call_pipeline(r, d)

    assert (second == first) is True

    changed = dataclasses.replace(first, open=1)
    assert field(changed, "open") == 1
    for f in dataclasses.fields(first):
        if f.name != "open":
            assert getattr(changed, f.name) == getattr(first, f.name)
    assert (second != changed) is True

    ledger_modeler = get_tool_module("ledger-modeler")
    assert ledger_pipeline.LEDGER_TABLES == ledger_modeler.FIXED
    assert isinstance(ledger_pipeline.LEDGER_TABLES, tuple)