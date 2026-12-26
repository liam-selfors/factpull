# hotdocs-criterion: sha256:a1753c28574ab8d10794fe66c1fef147fcefd67d6a1268d2afd32b03571c15e0
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import ledger_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def tool_module(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing, path
    return load_module(str(path), module_name), path


def call_it(r, d):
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
    assert os.listdir(r) == []
    assert os.listdir(d) == []

    first = call_it(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    fp_records, fp_path = tool_module("fp-records")
    cls = fp_records.LogicalModel
    if isinstance(model, cls):
        assert True
    else:
        # The class must still be the LogicalModel defined in the tool root's file.
        model_cls = type(model)
        assert model_cls.__name__ == "LogicalModel"
        mod = sys.modules.get(model_cls.__module__)
        assert mod is not None and getattr(mod, "__file__", None)
        assert Path(mod.__file__).resolve() == fp_path

    second = call_it(r, d)
    assert (second == first) is True
    changed = dataclasses.replace(first, open=1)
    assert (second != changed) is True

    ledger_modeler, _ = tool_module("ledger-modeler")
    party_resolver, _ = tool_module("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected