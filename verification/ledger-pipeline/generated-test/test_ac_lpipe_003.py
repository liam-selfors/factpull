# hotdocs-criterion: sha256:22cdbce6cdd539b7eb2355e588ee5545e33f7e096b0057a117b1278050805f09
import dataclasses
import importlib.util
import inspect
import os
import sys
from pathlib import Path

import ledger_pipeline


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


def module_path(slug):
    name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat.resolve()
    return (base / name / "__init__.py").resolve()


def get_module(slug):
    name = slug.replace("-", "_")
    path = module_path(slug)
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path:
            return existing
    return load_module(str(path), name)


def call(r, d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )


def test_ac_lpipe_003_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(r) == []
    assert os.listdir(d) == []

    first = call(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    expected_fp = module_path("fp-records")
    cls = type(model)
    assert cls.__name__ == "LogicalModel"
    assert Path(inspect.getfile(cls)).resolve() == expected_fp
    fp = sys.modules.get("fp_records")
    if fp is not None and getattr(fp, "__file__", None) and Path(fp.__file__).resolve() == expected_fp:
        assert isinstance(model, fp.LogicalModel)

    second = call(r, d)
    assert (second == first) is True
    changed = dataclasses.replace(first, open=1)
    assert (second != changed) is True

    ledger_modeler = get_module("ledger-modeler")
    party_resolver = get_module("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected