# hotdocs-criterion: sha256:7c47cd8d6f349639b8e295aadfeff61af8526b4d541456784effb4100ca55c83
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


def _tool_root():
    gen = next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _load_table_profiler(root):
    base = root / "gen" / "table-profiler"
    flat = base / "table_profiler.py"
    path = flat if flat.is_file() else base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "table_profiler")


def _fields_by_name(entity):
    return {field(f, "name"): f for f in field(entity, "fields")}


def test_ac_tmod_004_one_entity_per_profile_and_one_field_per_column():
    root = _tool_root()
    tp = _load_table_profiler(root)

    zeta = tp.TableProfile(
        name="zeta",
        source_id="z.csv",
        row_count=3,
        columns=[
            tp.ColumnProfile(
                name="id",
                source_name="ID",
                type="integer",
                nullable=True,
                null_count=1,
                distinct_count=2,
                max_length=1,
                unique=False,
            ),
            tp.ColumnProfile(
                name="note",
                source_name="Note",
                type="string(64)",
                nullable=False,
                null_count=0,
                distinct_count=3,
                max_length=40,
                unique=True,
            ),
        ],
        primary_key=["id"],
    )
    alpha = tp.TableProfile(
        name="alpha",
        source_id="a.csv",
        row_count=2,
        columns=[
            tp.ColumnProfile(
                name="code",
                source_name="Code",
                type="string(16)",
                nullable=False,
                null_count=0,
                distinct_count=2,
                max_length=3,
                unique=True,
            ),
        ],
        primary_key=["code"],
    )

    model = table_modeler.build_model([zeta, alpha], [], repo_root=str(root))

    entities = list(field(model, "entity_types"))
    assert [field(e, "name") for e in entities] == ["zeta", "alpha"]

    zeta_entity, alpha_entity = entities

    zeta_fields = _fields_by_name(zeta_entity)
    id_field = zeta_fields["id"]
    assert field(id_field, "nullable") is False
    assert field(id_field, "description") == 'From column "ID".'

    note_field = zeta_fields["note"]
    assert field(note_field, "type") == "string(64)"
    assert field(note_field, "nullable") is False
    assert field(note_field, "accepted_values") is None

    assert list(field(alpha_entity, "primary_key")) == ["code"]
    assert list(field(alpha_entity, "source_ids")) == ["a.csv"]

    for entity in entities:
        for f in field(entity, "fields"):
            assert not field(f, "name").endswith("_key"), (
                field(entity, "name"),
                field(f, "name"),
            )