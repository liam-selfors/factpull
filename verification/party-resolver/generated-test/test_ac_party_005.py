# hotdocs-criterion: sha256:1a0b82eadd73547c4898fb5034e052bdf0124944443f51858696f1542466821a
import importlib.util
import os
import sys
from pathlib import Path

import party_resolver


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(party_resolver.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dep_path(tool_root, slug):
    module_name = slug.replace("-", "_")
    base = tool_root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _reference_module(tool_root, slug):
    path, module_name = _dep_path(tool_root, slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def test_ac_party_005_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    tool_root = _tool_root()
    fp_records = _reference_module(tool_root, "fp-records")
    record_loader = _reference_module(tool_root, "record-loader")

    result = party_resolver.resolve_parties([], [], [], repo_root=str(r))

    model = field(result, "model")
    batches = field(result, "batches")
    parties = field(result, "parties")

    assert isinstance(model, fp_records.LogicalModel), (
        "model is " + repr(type(model)) + " from " + repr(getattr(sys.modules.get(type(model).__module__), "__file__", None))
    )
    assert isinstance(batches, list)
    for batch in batches:
        assert isinstance(batch, record_loader.RowBatch), (
            "batch is " + repr(type(batch)) + " from "
            + repr(getattr(sys.modules.get(type(batch).__module__), "__file__", None))
        )
    assert parties == []
    assert not (r / "gen").exists()