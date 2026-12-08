# hotdocs-criterion: sha256:f350dceb78e37e0196cc5caeee3dc25b9ad4e69684235f14587513f5f5fd65ef
import importlib.util
import sys
from pathlib import Path

import pytest

import table_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _dep_path(slug, module_name):
    return (_tool_root() / "gen" / slug / (module_name + ".py")).resolve()


@pytest.fixture
def restore_modules():
    names = ["fp_records", "table_profiler"]
    saved = {n: sys.modules.get(n) for n in names}
    try:
        yield
    finally:
        for n, m in saved.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m


def _make_profile():
    tp = load_module(str(_dep_path("table-profiler", "table_profiler")), "table_profiler")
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


def test_falls_back_to_tool_root_when_repo_root_has_no_gen(tmp_path, restore_modules):
    d = tmp_path / "empty"
    d.mkdir()
    assert not (d / "gen").exists()

    profile = _make_profile()
    model = table_modeler.build_model([profile], [], repo_root=str(d))

    entity_types = list(field(model, "entity_types"))
    assert len(entity_types) == 1
    assert field(entity_types[0], "name") == "a"


def test_reuses_module_already_in_sys_modules_for_same_file(
    tmp_path, monkeypatch, restore_modules
):
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)

    profile = _make_profile()

    fp_path = _dep_path("fp-records", "fp_records")
    fresh = load_module(str(fp_path), "fp_records")
    assert sys.modules["fp_records"] is fresh

    result = table_modeler.build_model([profile], [])

    assert sys.modules["fp_records"] is fresh
    assert isinstance(result, fresh.LogicalModel)