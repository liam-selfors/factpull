# hotdocs-criterion: sha256:adcab548f9e451f6bbad379a4d3ce44c1751f6d985c5e0a7b3123166c409be75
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


def _dep_path(root, slug, module_name):
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_table_profiler(root):
    path = _dep_path(root, "table-profiler", "table_profiler")
    existing = sys.modules.get("table_profiler")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_profiler")


def _col(tp, name, type_, nullable):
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
    root = _tool_root()
    tp = _load_table_profiler(root)

    profile_a = tp.TableProfile(
        name="a",
        source_id="sources/a.csv",
        row_count=2,
        columns=[_col(tp, "a_id", "integer", False)],
        primary_key=["a_id"],
    )
    profile_b = tp.TableProfile(
        name="b",
        source_id="sources/b.csv",
        row_count=2,
        columns=[
            _col(tp, "b_id", "integer", False),
            _col(tp, "a_id", "integer", False),
            _col(tp, "a2", "integer", True),
        ],
        primary_key=["b_id"],
    )
    inclusions = [
        tp.Inclusion(from_table="b", from_column="a2", to_table="a", to_column="a_id"),
        tp.Inclusion(from_table="ghost", from_column="x", to_table="a", to_column="a_id"),
        tp.Inclusion(from_table="b", from_column="a_id", to_table="a", to_column="a_id"),
    ]

    model = table_modeler.build_model([profile_a, profile_b], inclusions, repo_root=str(root))

    rels = list(field(model, "relationships"))
    actual = [
        {
            "name": field(r, "name"),
            "from_entity": field(r, "from_entity"),
            "from_fields": list(field(r, "from_fields")),
            "to_entity": field(r, "to_entity"),
            "to_fields": list(field(r, "to_fields")),
            "nullable": field(r, "nullable"),
        }
        for r in rels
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
    for r in rels:
        assert field(r, "nullable") is True or field(r, "nullable") is False