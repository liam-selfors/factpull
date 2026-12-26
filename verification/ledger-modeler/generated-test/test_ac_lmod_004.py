# hotdocs-criterion: sha256:fef2b0259ebe3307e2e431556f684bd2acb65169df7a444727cb8ed4214e8a73
import importlib.util
import inspect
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


def tool_root():
    gen = next(p for p in Path(ledger_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def dep_path(root, slug):
    module_name = slug.replace("-", "_")
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat.resolve()
    return (base / module_name / "__init__.py").resolve()


def get_shared_module(path, module_name):
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_ac_lmod_004_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(r) == []

    root = tool_root()
    fp_path = dep_path(root, "fp-records")
    rl_path = dep_path(root, "record-loader")
    assert fp_path.is_file()
    assert rl_path.is_file()

    fp_records = get_shared_module(fp_path, "fp_records")
    record_loader = get_shared_module(rl_path, "record_loader")

    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(r))
    model, batches = result

    assert type(model).__name__ == "LogicalModel"
    assert Path(inspect.getfile(type(model))).resolve() == fp_path
    assert isinstance(model, fp_records.LogicalModel)

    batches = list(batches)
    assert len(batches) == len(ledger_modeler.FIXED)
    for batch in batches:
        assert type(batch).__name__ == "RowBatch"
        assert Path(inspect.getfile(type(batch))).resolve() == rl_path
        assert isinstance(batch, record_loader.RowBatch)