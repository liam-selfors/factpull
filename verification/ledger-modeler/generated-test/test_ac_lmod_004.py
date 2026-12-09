# hotdocs-criterion: sha256:1967d6a5698c100c58256531878dc5f85b516cf631a5e26d451558b26e87f469
import importlib.util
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


def _tool_root():
    gen = next(
        p for p in Path(ledger_modeler.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _dep_path(tool_root, slug, module_name):
    base = tool_root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _get_tool_module(tool_root, slug, module_name):
    path = _dep_path(tool_root, slug, module_name).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_ac_lmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    tool_root = _tool_root()
    # Load (or reuse) the tool root's copies first: dependency loading reuses a
    # module already in sys.modules under the same name and file, so the
    # classes checked below are the very ones model_ledger uses.
    fp_records = _get_tool_module(tool_root, "fp-records", "fp_records")
    record_loader = _get_tool_module(tool_root, "record-loader", "record_loader")

    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(r))

    model, batches = result
    assert isinstance(model, fp_records.LogicalModel)
    batches = list(batches)
    assert len(batches) == len(ledger_modeler.FIXED)
    for batch in batches:
        assert isinstance(batch, record_loader.RowBatch)