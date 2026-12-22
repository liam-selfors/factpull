# hotdocs-criterion: sha256:ef5253b09abbc93e5b8a0515b7b02990bda384a557ab6ef3480eb5f4139508f5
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
    gen = next(p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _table_profiler(repo_root):
    base = Path(repo_root) / "gen" / "table-profiler"
    flat = base / "table_profiler.py"
    path = flat if flat.is_file() else base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_profiler")


def _column(tp, name, type_, nullable):
    return tp.ColumnProfile(
        name=name,
        source_name=name,
        type=type_,
        nullable=nullable,
        null_count=1 if nullable else 0,
        distinct_count=1,
        max_length=4,
        unique=False,
    )


def _entity(model, name):
    for e in field(model, "entity_types"):
        if field(e, "name") == name:
            return e
    raise AssertionError("no entity " + repr(name))


def test_ac_tmod_005_surrogate_key_avoids_column_name_collisions():
    repo_root = str(_tool_root())
    tp = _table_profiler(repo_root)
    profile = tp.TableProfile(
        name="log",
        source_id="log.csv",
        row_count=2,
        columns=[
            _column(tp, "log_key", "string(16)", True),
            _column(tp, "log_key_2", "integer", True),
        ],
        primary_key=[],
    )

    model = table_modeler.build_model([profile], [], repo_root=repo_root)

    entity = _entity(model, "log")
    fields = field(entity, "fields")
    assert [field(f, "name") for f in fields] == ["log_key_3", "log_key", "log_key_2"]
    assert list(field(entity, "primary_key")) == ["log_key_3"]
    key = fields[0]
    assert field(key, "name") == "log_key_3"
    assert field(key, "type") == "bigint"
    assert field(key, "nullable") is False
    assert field(key, "description") == "Row number in the source, from 1."
    assert field(key, "accepted_values") is None


def test_ac_tmod_005_surrogate_key_plain():
    repo_root = str(_tool_root())
    tp = _table_profiler(repo_root)
    profile = tp.TableProfile(
        name="plain",
        source_id="plain.csv",
        row_count=2,
        columns=[_column(tp, "value", "integer", False)],
        primary_key=[],
    )

    model = table_modeler.build_model([profile], [], repo_root=repo_root)

    entity = _entity(model, "plain")
    assert [field(f, "name") for f in field(entity, "fields")] == ["plain_key", "value"]
    assert list(field(entity, "primary_key")) == ["plain_key"]