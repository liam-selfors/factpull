# hotdocs-criterion: sha256:8bd2173d47111cbe5a167e68513242c3b649b6ef05159ae7580cb7a74e43c060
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


def tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def get_module(path, module_name):
    path = Path(path).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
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


def test_ac_lpipe_003(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    root = tool_root()

    first = _call(r, d)
    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    expected_fp = (root / "gen" / "fp-records" / "fp_records.py").resolve()
    model_cls = type(model)
    assert model_cls.__name__ == "LogicalModel"
    assert Path(inspect.getfile(model_cls)).resolve() == expected_fp
    fp_module = sys.modules.get(model_cls.__module__)
    assert fp_module is not None
    assert Path(fp_module.__file__).resolve() == expected_fp
    assert isinstance(model, fp_module.LogicalModel)

    second = _call(r, d)
    assert (second == first) is True
    changed = dataclasses.replace(first, open=1)
    assert (second != changed) is True

    lm = get_module(root / "gen" / "ledger-modeler" / "ledger_modeler.py", "ledger_modeler")
    pr = get_module(root / "gen" / "party-resolver" / "party_resolver.py", "party_resolver")
    assert ledger_pipeline.LEDGER_TABLES == tuple(lm.FIXED) + tuple(pr.FIXED)