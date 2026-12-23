# hotdocs-criterion: sha256:f03dabb51de57c8f84f288c83cd8bd94aa40b1ec46d662f087409aa8d009161e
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


def dep_path(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def get_dependency(slug):
    path, module_name = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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


def test_ac_lpipe_003_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    first = call_pipeline(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    fp_records = get_dependency("fp-records")
    assert isinstance(field(first, "model"), fp_records.LogicalModel)

    second = call_pipeline(r, d)
    assert (second == first) is True

    altered = dataclasses.replace(first, open=1)
    assert (second != altered) is True

    ledger_modeler = get_dependency("ledger-modeler")
    party_resolver = get_dependency("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected