# hotdocs-criterion: sha256:419e634d180d4d18c294ee36bf10df5bce39e5cae6b25bef434315fccc165449
import dataclasses
import importlib.util
import os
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


def shared_module(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def call_pipeline(r, d):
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

    fp_records = shared_module("fp-records")

    first = call_pipeline(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert dict(field(first, "open_by_kind")) == {}

    fp_records_after = shared_module("fp-records")
    model = field(first, "model")
    assert isinstance(model, fp_records.LogicalModel) or isinstance(model, fp_records_after.LogicalModel)
    assert isinstance(model, fp_records_after.LogicalModel)

    second = call_pipeline(r, d)
    assert (second == first) is True
    altered = dataclasses.replace(first, open=1)
    assert (second != altered) is True

    ledger_modeler = shared_module("ledger-modeler")
    party_resolver = shared_module("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected