# hotdocs-criterion: sha256:9df8965397f01261f33f84cc03146c154fc994860a358ba747f9ded67ceed15d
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
    gen = next(
        p for p in Path(party_resolver.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _class_file(cls):
    return Path(inspect.getfile(cls)).resolve()


def test_resolve_parties_falls_back_to_tool_root_dependencies(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    monkeypatch.chdir(r)

    tool_root = _tool_root()
    fp_records_path = (tool_root / "gen" / "fp-records" / "fp_records.py").resolve()
    record_loader_path = (
        tool_root / "gen" / "record-loader" / "record_loader.py"
    ).resolve()
    assert fp_records_path.is_file()
    assert record_loader_path.is_file()

    build = party_resolver.resolve_parties([], [], [], repo_root=str(r))

    model = field(build, "model")
    batches = field(build, "batches")
    parties = field(build, "parties")

    # model is the tool root's fp-records LogicalModel
    model_cls = type(model)
    assert model_cls.__name__ == "LogicalModel"
    assert _class_file(model_cls) == fp_records_path
    loaded_fp = sys.modules.get(model_cls.__module__)
    if loaded_fp is not None and getattr(loaded_fp, "__file__", None):
        if Path(loaded_fp.__file__).resolve() == fp_records_path:
            assert isinstance(model, loaded_fp.LogicalModel)

    # each batch is the tool root's record-loader RowBatch
    assert len(list(batches)) > 0
    for batch in batches:
        batch_cls = type(batch)
        assert batch_cls.__name__ == "RowBatch"
        assert _class_file(batch_cls) == record_loader_path
        loaded_rl = sys.modules.get(batch_cls.__module__)
        if loaded_rl is not None and getattr(loaded_rl, "__file__", None):
            if Path(loaded_rl.__file__).resolve() == record_loader_path:
                assert isinstance(batch, loaded_rl.RowBatch)

    assert list(parties) == []
    assert parties == []

    # the repo root was not given a gen directory by the call
    assert not (r / "gen").exists()