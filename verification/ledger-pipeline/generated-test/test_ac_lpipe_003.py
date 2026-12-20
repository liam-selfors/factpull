# hotdocs-criterion: sha256:42c9048bd5dbf5e9ac97dfd512c53d4f4f15479ddee8b74861fdc9fb36a6d281
import dataclasses
import importlib.util
import inspect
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
    name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat.resolve()
    return (base / name / "__init__.py").resolve()


def load_dep(slug):
    # Mirrors the documented dependency-loading rule: reuse the module stored
    # under the dependency's module name when it is the same file.
    name = slug.replace("-", "_")
    path = dep_path(slug)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    return load_module(str(path), name)


def test_ac_lpipe_003_falls_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    d = tmp_path / "d"
    d.mkdir()
    assert not (r / "gen").exists()

    fp_records = load_dep("fp-records")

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

    model = field(first, "model")
    expected_fp = dep_path("fp-records")
    assert type(model).__name__ == "LogicalModel"
    assert Path(inspect.getfile(type(model))).resolve() == expected_fp
    assert isinstance(model, fp_records.LogicalModel)

    # The fallback must not have created anything under repo_root.
    assert not (r / "gen").exists()

    second = call()
    assert (second == first) is True

    changed = dataclasses.replace(first, open=1)
    assert field(changed, "open") == 1
    assert (second != changed) is True

    ledger_modeler = load_dep("ledger-modeler")
    party_resolver = load_dep("party-resolver")
    expected_tables = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert isinstance(ledger_pipeline.LEDGER_TABLES, tuple)
    assert ledger_pipeline.LEDGER_TABLES == expected_tables