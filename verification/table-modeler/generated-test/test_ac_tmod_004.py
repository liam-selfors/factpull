# hotdocs-criterion: sha256:1d1b2d3b3db95369d91a2548188e562513fc099f7bbd7dab3c6e2cfb342b4233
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


def _table_profiler(repo_root):
    base = Path(repo_root) / "gen" / "table-profiler"
    path = base / "table_profiler.py"
    if not path.is_file():
        path = base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "table_profiler")


def test_ac_tmod_004_profiles_map_to_entities_and_fields():
    repo_root = str(_tool_root())
    tp = _table_profiler(repo_root)

    zeta = tp.TableProfile(
        name="zeta",
        source_id="z.csv",
        row_count=2,
        columns=[
            tp.ColumnProfile(
                name="id",
                source_name="ID",
                type="integer",
                nullable=True,
                null_count=0,
                distinct_count=2,
                max_length=1,
                unique=True,
            ),
            tp.ColumnProfile(
                name="note",
                source_name="Note",
                type="string(64)",
                nullable=False,
                null_count=0,
                distinct_count=2,
                max_length=20,
                unique=False,
            ),
        ],
        primary_key=["id"],
    )
    alpha = tp.TableProfile(
        name="alpha",
        source_id="a.csv",
        row_count=1,
        columns=[
            tp.ColumnProfile(
                name="code",
                source_name="Code",
                type="string(16)",
                nullable=False,
                null_count=0,
                distinct_count=1,
                max_length=3,
                unique=True,
            ),
        ],
        primary_key=["code"],
    )

    model = table_modeler.build_model([zeta, alpha], [], repo_root=repo_root)

    entities = list(field(model, "entity_types"))
    assert [field(e, "name") for e in entities] == ["zeta", "alpha"]

    z, a = entities
    z_fields = {field(f, "name"): f for f in field(z, "fields")}

    id_field = z_fields["id"]
    assert field(id_field, "nullable") is False
    assert field(id_field, "description") == 'From column "ID".'

    note_field = z_fields["note"]
    assert field(note_field, "type") == "string(64)"
    assert field(note_field, "nullable") is False
    assert field(note_field, "accepted_values") is None

    assert list(field(a, "primary_key")) == ["code"]
    assert list(field(a, "source_ids")) == ["a.csv"]

    for e in entities:
        for f in field(e, "fields"):
            assert not field(f, "name").endswith("_key")