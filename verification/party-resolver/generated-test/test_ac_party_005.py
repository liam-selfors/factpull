# hotdocs-criterion: sha256:9afb3595d503fa6feed7a08e35b7baaae1f44da78c55a51ef1dad150e7a8f792
"""AC-PARTY-005: with no gen directory under repo_root, resolve_parties loads its
dependencies from the tool root (the parent of the gen directory holding
party_resolver.py)."""

import importlib.util
import inspect
import sys
from pathlib import Path

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(party_resolver.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dep_path(tool_root, slug):
    module_name = slug.replace("-", "_")
    base = tool_root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def test_ac_party_005_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    tool_root = _tool_root()
    fp_path = _dep_path(tool_root, "fp-records")
    rl_path = _dep_path(tool_root, "record-loader")
    assert fp_path.is_file()
    assert rl_path.is_file()

    # Load the tool root's copies first; the dependency-loading rule makes the
    # resolver reuse a sys.modules entry whose __file__ is the same file.
    fp_records = load_module(str(fp_path), "fp_records")
    record_loader = load_module(str(rl_path), "record_loader")

    result = party_resolver.resolve_parties([], [], [], repo_root=str(r))

    model = field(result, "model")
    batches = field(result, "batches")
    parties = field(result, "parties")

    # The model's class comes from the tool root's fp_records.py.
    assert type(model).__name__ == "LogicalModel"
    assert Path(inspect.getfile(type(model))).resolve() == fp_path.resolve()
    assert isinstance(model, fp_records.LogicalModel)

    # Each batch's class comes from the tool root's record_loader.py.
    assert len(list(batches)) > 0
    for batch in batches:
        assert type(batch).__name__ == "RowBatch"
        assert Path(inspect.getfile(type(batch))).resolve() == rl_path.resolve()
        assert isinstance(batch, record_loader.RowBatch)

    assert parties == []

    # Nothing was created under the empty repo_root.
    assert not (r / "gen").exists()