# hotdocs-criterion: sha256:b9121b4c629fbc1ec9a5180c0d6c7f1c3f2bade796f882bf0b31952c8378cbf1
import importlib.util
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


def tool_gen_dir():
    return next(p for p in Path(party_resolver.__file__).resolve().parents if p.name == "gen")


def dependency_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def shared_module(path, module_name):
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == Path(path).resolve():
            return existing
    return load_module(str(path), module_name)


def test_ac_party_005_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    build = party_resolver.resolve_parties([], [], [], repo_root=str(r))

    gen = tool_gen_dir()
    fp_records_path = dependency_path(gen, "fp-records")
    record_loader_path = dependency_path(gen, "record-loader")
    assert fp_records_path.is_file()
    assert record_loader_path.is_file()

    fp_records = shared_module(fp_records_path, "fp_records")
    record_loader = shared_module(record_loader_path, "record_loader")

    model = field(build, "model")
    assert isinstance(model, fp_records.LogicalModel)

    batches = field(build, "batches")
    assert len(batches) == 2
    for batch in batches:
        assert isinstance(batch, record_loader.RowBatch)

    assert field(build, "parties") == []