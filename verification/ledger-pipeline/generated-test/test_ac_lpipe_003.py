# hotdocs-criterion: sha256:a79904db8b3de3ca4f85328746780daeb097c2003010c64edb6db32f881326d9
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
        return flat.resolve(), module_name
    return (base / module_name / "__init__.py").resolve(), module_name


def get_dep(slug):
    # Mirrors the dependency-loading rule: reuse a module already loaded from
    # the same file under the dependency's module name, else load it.
    path, module_name = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def call_it(r, d):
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

    first = call_it(r, d)

    assert field(first, "runs_added") == 0
    assert field(first, "observations_added") == 0
    assert field(first, "open") == 0
    assert field(first, "accepted") == 0
    assert field(first, "resolved") == 0
    assert field(first, "open_by_kind") == {}

    model = field(first, "model")
    fp_records = get_dep("fp-records")
    assert isinstance(model, fp_records.LogicalModel)

    second = call_it(r, d)
    assert (second == first) is True

    if dataclasses.is_dataclass(first):
        altered = dataclasses.replace(first, open=1)
    else:
        altered = dict(first)
        altered["open"] = 1
    assert (first != altered) is True

    ledger_modeler = get_dep("ledger-modeler")
    party_resolver = get_dep("party-resolver")
    expected = tuple(ledger_modeler.FIXED) + tuple(party_resolver.FIXED)
    assert ledger_pipeline.LEDGER_TABLES == expected