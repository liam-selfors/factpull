# hotdocs-criterion: sha256:486f41b44fa04f9a6dfd5616702b2bbd70677d7e5dbe1750936e2d59a34099f0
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


def _tool_gen_dir():
    return next(
        p for p in Path(ledger_modeler.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(gen, slug, module_name):
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared_module(path, module_name):
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None:
            try:
                if Path(existing_file).resolve() == Path(path).resolve():
                    return existing
            except OSError:
                pass
    return load_module(str(path), module_name)


def test_ac_lmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    gen = _tool_gen_dir()
    fp_path = _dep_path(gen, "fp-records", "fp_records")
    rl_path = _dep_path(gen, "record-loader", "record_loader")
    assert fp_path.is_file()
    assert rl_path.is_file()

    fp_records = _shared_module(fp_path, "fp_records")
    record_loader = _shared_module(rl_path, "record_loader")

    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(r))

    model, batches = result
    assert isinstance(model, fp_records.LogicalModel)

    batches = list(batches)
    assert len(batches) == len(ledger_modeler.FIXED)
    for batch in batches:
        assert isinstance(batch, record_loader.RowBatch)

    # repo_root must remain without a gen directory
    assert not os.path.exists(os.path.join(str(r), "gen"))