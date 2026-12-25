# hotdocs-criterion: sha256:058e70b0a3d7fbb271be3eae8ed795e538f6cc56c68122ebd309059f451856bc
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


def tool_gen():
    return next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")


def dependency(slug):
    module_name = slug.replace("-", "_")
    base = tool_gen() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and Path(existing_file).resolve() == path:
        return existing
    return load_module(str(path), module_name)


def test_ac_lpipe_003(tmp_path):
    r = tmp_path / "r"
    d = tmp_path / "d"
    r.mkdir()
    d.mkdir()
    assert not (r / "gen").exists()

    def call():
        return ledger_pipeline.record_and_detect(
            [],
            {},
            ledger_dir=str(d / "led"),
            model_name=None,
            now="2026-12-09T11:00:00Z",
            repo_root=str(r),
        )

    first = call()
    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    fp_records = dependency("fp-records")
    assert isinstance(field(first, "model"), fp_records.LogicalModel)

    second = call()
    assert (second == first) is True
    changed = dataclasses.replace(first, open=1)
    assert (second != changed) is True

    ledger_modeler = dependency("ledger-modeler")
    party_resolver = dependency("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert tuple(ledger_pipeline.LEDGER_TABLES) == expected
    assert ledger_pipeline.LEDGER_TABLES == expected