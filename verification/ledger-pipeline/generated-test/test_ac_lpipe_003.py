# hotdocs-criterion: sha256:d610f3c3268ccf5117de403a38d2c28a7c8a04385eb7acfa08693d540200bdd0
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
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == Path(path).resolve():
            return existing
    return load_module(str(path), module_name)


def call_once(r, d):
    return ledger_pipeline.record_and_detect(
        [],
        {},
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )


def is_instance_of_class_in_file(obj, class_name, path):
    target = Path(path).resolve()
    for cls in type(obj).__mro__:
        if cls.__name__ != class_name:
            continue
        try:
            f = inspect.getfile(cls)
        except TypeError:
            continue
        if Path(f).resolve() == target:
            return True
    return False


def test_empty_build_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    first = call_once(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    fp_path = tool_root() / "gen" / "fp-records" / "fp_records.py"
    assert fp_path.is_file()
    model = field(first, "model")
    assert is_instance_of_class_in_file(model, "LogicalModel", fp_path)
    fp_records = get_module(fp_path, "fp_records")
    assert isinstance(model, fp_records.LogicalModel)

    second = call_once(r, d)
    assert (second == first) is True

    changed = dataclasses.replace(first, open=1)
    for f in dataclasses.fields(first):
        if f.name != "open":
            assert getattr(changed, f.name) == getattr(first, f.name)
    assert field(changed, "open") == 1
    assert (second != changed) is True


def test_ledger_tables_equals_fixed_tuples():
    root = tool_root()
    lm_path = root / "gen" / "ledger-modeler" / "ledger_modeler.py"
    pr_path = root / "gen" / "party-resolver" / "party_resolver.py"
    ledger_modeler = get_module(lm_path, "ledger_modeler")
    party_resolver = get_module(pr_path, "party_resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected
    assert isinstance(ledger_pipeline.LEDGER_TABLES, tuple)