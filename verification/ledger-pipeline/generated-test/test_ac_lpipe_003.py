# hotdocs-criterion: sha256:8131ad7ec4b2b26e151ee8a5469e74c027d40e67cdb75eb1f69d8adc35db2cb3
import dataclasses
import importlib.util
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


def module_path(slug):
    base = tool_root() / "gen" / slug
    name = slug.replace("-", "_")
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    return base / name / "__init__.py"


def get_or_load(slug):
    # Mirrors the dependency-loading rule: reuse a module already held under the
    # dependency's module name when its file is the same, so classes are shared.
    name = slug.replace("-", "_")
    path = module_path(slug).resolve()
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), name)


def test_ac_lpipe_003(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    fp_records = get_or_load("fp-records")

    def build():
        return ledger_pipeline.record_and_detect(
            [],
            {},
            ledger_dir=str(d / "led"),
            model_name=None,
            now="2026-12-09T11:00:00Z",
            repo_root=str(r),
        )

    first = build()

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    logical_model_cls = fp_records.LogicalModel
    assert isinstance(model, logical_model_cls), (
        "model is " + repr(type(model)) + " from " + repr(getattr(type(model), "__module__", None))
        + ", expected LogicalModel of " + repr(str(module_path("fp-records")))
    )

    second = build()
    assert (second == first) is True

    changed = dataclasses.replace(first, open=1)
    assert (second != changed) is True

    ledger_modeler = get_or_load("ledger-modeler")
    party_resolver = get_or_load("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert isinstance(ledger_pipeline.LEDGER_TABLES, tuple)
    assert ledger_pipeline.LEDGER_TABLES == expected