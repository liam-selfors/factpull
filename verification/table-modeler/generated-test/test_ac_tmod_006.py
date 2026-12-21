# hotdocs-criterion: sha256:87aaca433a90e7770263c2ec4d504d89a4948566c68d1db88f4a10bcf4d7ad78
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
    gen = next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )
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


def _column(tp, name, type_, nullable):
    return tp.ColumnProfile(
        name=name,
        source_name=name,
        type=type_,
        nullable=nullable,
        null_count=1 if nullable else 0,
        distinct_count=2,
        max_length=1,
        unique=not nullable,
    )


def test_relationships_follow_inclusion_order_and_skip_unprofiled_tables():
    repo_root = str(_tool_root())
    tp = _load_table_profiler(repo_root)

    profile_a = tp.TableProfile(
        name="a",
        source_id="sources/a.csv",
        row_count=2,
        columns=[_column(tp, "a_id", "integer", False)],
        primary_key=["a_id"],
    )
    profile_b = tp.TableProfile(
        name="b",
        source_id="sources/b.csv",
        row_count=2,
        columns=[
            _column(tp, "b_id", "integer", False),
            _column(tp, "a_id", "integer", False),
            _column(tp, "a2", "integer", True),
        ],
        primary_key=["b_id"],
    )
    profiles = [profile_a, profile_b]
    inclusions = [
        tp.Inclusion(from_table="b", from_column="a2", to_table="a", to_column="a_id"),
        tp.Inclusion(from_table="ghost", from_column="x", to_table="a", to_column="a_id"),
        tp.Inclusion(from_table="b", from_column="a_id", to_table="a", to_column="a_id"),
    ]

    model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

    relationships = list(field(model, "relationships"))
    actual = [
        {
            "name": field(r, "name"),
            "from_entity": field(r, "from_entity"),
            "from_fields": list(field(r, "from_fields")),
            "to_entity": field(r, "to_entity"),
            "to_fields": list(field(r, "to_fields")),
            "nullable": field(r, "nullable"),
        }
        for r in relationships
    ]
    expected = [
        {
            "name": "b_a2",
            "from_entity": "b",
            "from_fields": ["a2"],
            "to_entity": "a",
            "to_fields": ["a_id"],
            "nullable": True,
        },
        {
            "name": "b_a_id",
            "from_entity": "b",
            "from_fields": ["a_id"],
            "to_entity": "a",
            "to_fields": ["a_id"],
            "nullable": False,
        },
    ]
    assert actual == expected
    assert actual[0]["nullable"] is True
    assert actual[1]["nullable"] is False