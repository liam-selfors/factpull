# hotdocs-criterion: sha256:8c44f12646960d42a37172758712daeba1e27e2c682ac1cf18d7ebfce83a314f
import dataclasses
import importlib.util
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
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def test_ac_lpipe_003(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    d = tmp_path / "d"
    d.mkdir()
    assert not (r / "gen").exists()

    fp_records = tool_module("fp-records")

    kwargs = dict(
        ledger_dir=str(d / "led"),
        model_name=None,
        now="2026-12-09T11:00:00Z",
        repo_root=str(r),
    )
    first = ledger_pipeline.record_and_detect([], {}, **kwargs)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}
    assert isinstance(field(first, "model"), fp_records.LogicalModel)

    second = ledger_pipeline.record_and_detect([], {}, **kwargs)
    assert (second == first) is True
    other = dataclasses.replace(first, open=1)
    assert (second != other) is True

    ledger_modeler = tool_module("ledger-modeler")
    party_resolver = tool_module("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected