# hotdocs-criterion: sha256:1de6744036d13077f1d13746400793686a34eece2c020ba3303b2c5d87a1b40d
import importlib.util
import inspect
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


def tool_root():
    gen = next(p for p in Path(party_resolver.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def test_ac_party_005_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()

    root = tool_root()
    fp_path = root / "gen" / "fp-records" / "fp_records.py"
    rl_path = root / "gen" / "record-loader" / "record_loader.py"
    assert fp_path.is_file()
    assert rl_path.is_file()

    saved = {name: sys.modules.get(name) for name in ("fp_records", "record_loader")}
    try:
        fp_records = load_module(str(fp_path), "fp_records")
        record_loader = load_module(str(rl_path), "record_loader")

        build = party_resolver.resolve_parties([], [], [], repo_root=str(r))

        model = field(build, "model")
        batches = field(build, "batches")
        parties = field(build, "parties")

        assert Path(inspect.getfile(type(model))).resolve() == fp_path.resolve()
        assert type(model).__name__ == "LogicalModel"
        assert isinstance(model, fp_records.LogicalModel)

        batches = list(batches)
        for batch in batches:
            assert Path(inspect.getfile(type(batch))).resolve() == rl_path.resolve()
            assert type(batch).__name__ == "RowBatch"
            assert isinstance(batch, record_loader.RowBatch)

        assert list(parties) == []
    finally:
        for name, mod in saved.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod