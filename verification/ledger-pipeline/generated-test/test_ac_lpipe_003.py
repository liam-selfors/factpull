# hotdocs-criterion: sha256:478724a9f24e16ae087dd5f78780f61f72df5b2cef12092009b66a6cbfac7090
import dataclasses
import importlib.util
import inspect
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


def _tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _shared_module(path, module_name):
    # Per dependency loading: a module already in sys.modules under the
    # dependency's module name whose __file__ resolves to the same file is reused.
    path = Path(path).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _call(r, d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )


def test_ac_lpipe_003_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    tool_root = _tool_root()
    fp_path = (tool_root / "gen" / "fp-records" / "fp_records.py").resolve()
    assert fp_path.is_file()
    fp_records = _shared_module(fp_path, "fp_records")
    LogicalModel = fp_records.LogicalModel

    first = _call(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    model_cls = type(model)
    same_class_file = (
        model_cls.__name__ == "LogicalModel"
        and Path(inspect.getfile(model_cls)).resolve() == fp_path
    )
    assert isinstance(model, LogicalModel) or same_class_file
    assert same_class_file

    second = _call(r, d)

    assert (second == first) is True
    altered = dataclasses.replace(first, open=1)
    assert (second != altered) is True

    lm_path = (tool_root / "gen" / "ledger-modeler" / "ledger_modeler.py").resolve()
    assert lm_path.is_file()
    ledger_modeler = _shared_module(lm_path, "ledger_modeler")
    assert isinstance(ledger_pipeline.LEDGER_TABLES, tuple)
    assert ledger_pipeline.LEDGER_TABLES == ledger_modeler.FIXED