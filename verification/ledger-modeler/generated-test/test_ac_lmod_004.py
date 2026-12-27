# hotdocs-criterion: sha256:d5966c5974040f5ef37ad602fc65a74eb2b8c4124509d8a9e817193a6d27c0ba
"""AC-LMOD-004: with no gen directory under repo_root, model_ledger falls back
to the tool root's fp-records and record-loader, so the model is the tool
root's LogicalModel and each batch is the tool root's RowBatch."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import ledger_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_gen():
    return next(
        p for p in Path(ledger_modeler.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _tool_gen() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _tool_root_module(slug):
    path, module_name = _dep_path(slug)
    assert path.is_file(), "tool root copy of " + slug + " not found at " + str(path)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def test_ac_lmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fp_records = _tool_root_module("fp-records")
    record_loader = _tool_root_module("record-loader")

    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(r))

    model, batches = result
    assert isinstance(model, fp_records.LogicalModel), (
        "model is " + repr(type(model)) + " from "
        + repr(getattr(sys.modules.get(type(model).__module__), "__file__", None))
    )

    batches = list(batches)
    assert len(batches) == len(ledger_modeler.FIXED)
    for batch in batches:
        assert isinstance(batch, record_loader.RowBatch), (
            "batch is " + repr(type(batch)) + " from "
            + repr(getattr(sys.modules.get(type(batch).__module__), "__file__", None))
        )