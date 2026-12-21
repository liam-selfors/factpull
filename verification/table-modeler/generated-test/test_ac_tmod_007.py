# hotdocs-criterion: sha256:dbc2fae51b0caed8d9c214affb54f10cb0126f8cabcfba866870bfde62fa1b4f
import importlib.util
import sys
from pathlib import Path

import table_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def dependency_path(slug, module_name):
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


_MISSING = object()


def make_profile():
    table_profiler = load_module(
        str(dependency_path("table-profiler", "table_profiler")), "table_profiler"
    )
    column = table_profiler.ColumnProfile(
        name="a_id",
        source_name="a_id",
        type="integer",
        nullable=False,
        null_count=0,
        distinct_count=1,
        max_length=1,
        unique=True,
    )
    return table_profiler.TableProfile(
        name="a",
        source_id="sources/a.csv",
        row_count=1,
        columns=[column],
        primary_key=["a_id"],
    )


def test_ac_tmod_007_falls_back_to_tool_root_and_reuses_loaded_module(tmp_path, monkeypatch):
    saved = {
        name: sys.modules.get(name, _MISSING)
        for name in ("fp_records", "table_profiler")
    }
    try:
        # Scenario 1: repo_root has no gen directory -> tool root is used.
        d = tmp_path / "empty"
        d.mkdir()
        assert not (d / "gen").exists()

        profile = make_profile()
        result = table_modeler.build_model([profile], [], repo_root=str(d))
        entity_types = list(field(result, "entity_types"))
        assert [field(e, "name") for e in entity_types] == ["a"]

        # Scenario 2: a fresh fp_records module already in sys.modules is reused.
        cwd = tmp_path / "cwd"
        cwd.mkdir()
        monkeypatch.chdir(cwd)

        profile = make_profile()
        fp_records = load_module(
            str(dependency_path("fp-records", "fp_records")), "fp_records"
        )
        assert sys.modules["fp_records"] is fp_records

        result2 = table_modeler.build_model([profile], [])

        assert sys.modules["fp_records"] is fp_records
        assert isinstance(result2, fp_records.LogicalModel)
        assert [field(e, "name") for e in field(result2, "entity_types")] == ["a"]
    finally:
        for name, value in saved.items():
            if value is _MISSING:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value