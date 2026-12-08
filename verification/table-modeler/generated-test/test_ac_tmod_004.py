# hotdocs-criterion: sha256:419291a24071454d5802d2380a74ac72ea7f1a700be18c176997518548e9de28
import importlib.util
import os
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


def _tool_root():
    gen = next(p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_table_profiler(repo_root):
    base = Path(repo_root) / "gen" / "table-profiler"
    flat = base / "table_profiler.py"
    path = flat if flat.is_file() else base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "table_profiler")


def _col(tp, name, source_name, type_, nullable, null_count, distinct_count, max_length, unique):
    return tp.ColumnProfile(
        name=name,
        source_name=source_name,
        type=type_,
        nullable=nullable,
        null_count=null_count,
        distinct_count=distinct_count,
        max_length=max_length,
        unique=unique,
    )


def test_ac_tmod_004_entity_and_field_mapping():
    repo_root = str(_tool_root())
    tp = _load_table_profiler(repo_root)

    zeta = tp.TableProfile(
        name="zeta",
        source_id="z.csv",
        row_count=2,
        columns=[
            _col(tp, "id", "ID", "integer", True, 1, 1, 1, False),
            _col(tp, "note", "Note", "string(64)", False, 0, 2, 40, False),
        ],
        primary_key=["id"],
    )
    alpha = tp.TableProfile(
        name="alpha",
        source_id="a.csv",
        row_count=2,
        columns=[
            _col(tp, "code", "Code", "string(16)", False, 0, 2, 3, True),
        ],
        primary_key=["code"],
    )

    model = table_modeler.build_model([zeta, alpha], [], repo_root=repo_root)

    entities = list(field(model, "entity_types"))
    assert [field(e, "name") for e in entities] == ["zeta", "alpha"]

    z, a = entities

    z_fields = {field(f, "name"): f for f in field(z, "fields")}
    assert "id" in z_fields
    assert "note" in z_fields

    z_id = z_fields["id"]
    assert field(z_id, "nullable") is False
    assert field(z_id, "description") == 'From column "ID".'

    z_note = z_fields["note"]
    assert field(z_note, "type") == "string(64)"
    assert field(z_note, "nullable") is False
    assert field(z_note, "accepted_values") is None

    assert list(field(a, "primary_key")) == ["code"]
    assert list(field(a, "source_ids")) == ["a.csv"]

    for e in entities:
        for f in field(e, "fields"):
            assert not field(f, "name").endswith("_key"), (field(e, "name"), field(f, "name"))