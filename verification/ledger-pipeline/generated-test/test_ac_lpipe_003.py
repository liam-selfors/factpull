# hotdocs-criterion: sha256:e7ed8b9def1ddc5610c56636e27a78d7d4d65d40abf908c14acdb1444f93b6af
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


def tool_gen():
    return next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")


def dep_path(slug):
    base = tool_gen() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def get_dep(slug):
    path, module_name = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def call_once(r, d):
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

    # Make the tool root's fp_records available under its module name, so the
    # pipeline's dependency loading (which reuses a module for the same file)
    # and this test share one copy of its classes.
    fp_records = get_dep("fp-records")

    first = call_once(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    fp_records = get_dep("fp-records")
    assert isinstance(model, fp_records.LogicalModel)

    second = call_once(r, d)
    assert (second == first) is True

    changed = dataclasses.replace(first, open=1)
    for f in dataclasses.fields(first):
        if f.name != "open":
            assert getattr(changed, f.name) == getattr(first, f.name)
    assert field(changed, "open") == 1
    assert (first != changed) is True

    ledger_modeler = get_dep("ledger-modeler")
    party_resolver = get_dep("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert tuple(ledger_pipeline.LEDGER_TABLES) == expected
    assert ledger_pipeline.LEDGER_TABLES == expected