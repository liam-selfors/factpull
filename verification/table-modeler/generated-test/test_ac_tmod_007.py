# hotdocs-criterion: sha256:84aeee9eb16b144fdacbd3214f77d3a979d971100cef0386592a5aafdd3ada4f
"""AC-TMOD-007: build_model loads fp-records and table-profiler by file path,
falling back to the tool root and reusing a module already in sys.modules
for the same file (R-TMOD-004)."""

import importlib.util
import sys
from pathlib import Path

import table_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )


def _dependency_path(slug, module_name):
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_tool_table_profiler():
    return load_module(
        str(_dependency_path("table-profiler", "table_profiler")), "table_profiler"
    )


def _make_profile(tp):
    column = tp.ColumnProfile(
        name="a_id",
        source_name="a_id",
        type="integer",
        nullable=False,
        null_count=0,
        distinct_count=1,
        max_length=1,
        unique=True,
    )
    return tp.TableProfile(
        name="a",
        source_id="sources/a.csv",
        row_count=1,
        columns=[column],
        primary_key=["a_id"],
    )


def _entity_names(model):
    return [field(e, "name") for e in field(model, "entity_types")]


def test_falls_back_to_tool_root_when_repo_root_has_no_gen(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    assert not (d / "gen").exists()
    assert list(d.iterdir()) == []

    tp = _load_tool_table_profiler()
    profile = _make_profile(tp)

    model = table_modeler.build_model([profile], [], repo_root=str(d))

    assert _entity_names(model) == ["a"]


def test_reuses_module_already_in_sys_modules_for_same_file(tmp_path, monkeypatch):
    d = tmp_path / "work"
    d.mkdir()
    # Default repo_root is the current working directory; make it one with no gen.
    monkeypatch.chdir(d)

    tp = _load_tool_table_profiler()
    profile = _make_profile(tp)

    fp_path = _dependency_path("fp-records", "fp_records")
    fresh = load_module(str(fp_path), "fp_records")
    sys.modules["fp_records"] = fresh

    result = table_modeler.build_model([profile], [])

    assert sys.modules["fp_records"] is fresh
    assert isinstance(result, fresh.LogicalModel)
    assert _entity_names(result) == ["a"]