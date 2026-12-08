# hotdocs-criterion: sha256:64240dc0b499bcd0cde5f79a7fc157fd6a97225bc38034e042aef16f47b9164f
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


def _load_dependency(slug, module_name):
    path = _dependency_path(slug, module_name).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_relationships_one_per_inclusion_with_both_profiles(tmp_path):
    # An empty repo_root has no gen/ directory, so the target loads its
    # dependencies from the tool root, the same files the test loads here.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    table_profiler = _load_dependency("table-profiler", "table_profiler")

    customers = table_profiler.profile_table(
        "customers",
        "sources/customers.csv",
        ["customer_id"],
        [["1"], ["2"]],
    )
    orders = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["order_id", "customer_id"],
        [["10", "1"], ["11", None]],
    )
    profiles = [customers, orders]

    inclusions = [
        table_profiler.Inclusion(
            from_table="orders",
            from_column="customer_id",
            to_table="customers",
            to_column="customer_id",
        ),
        table_profiler.Inclusion(
            from_table="orders",
            from_column="customer_id",
            to_table="ghosts",
            to_column="ghost_id",
        ),
    ]

    model = table_modeler.build_model(profiles, inclusions, repo_root=str(repo_root))

    relationships = list(field(model, "relationships"))
    assert len(relationships) == 1

    rel = relationships[0]
    assert field(rel, "name") == "orders_customer_id"
    assert field(rel, "from_entity") == "orders"
    assert list(field(rel, "from_fields")) == ["customer_id"]
    assert field(rel, "to_entity") == "customers"
    assert list(field(rel, "to_fields")) == ["customer_id"]
    assert field(rel, "nullable") is True

    if not isinstance(rel, dict):
        fp_records = _load_dependency("fp-records", "fp_records")
        expected = fp_records.Relationship(
            name="orders_customer_id",
            from_entity="orders",
            from_fields=["customer_id"],
            to_entity="customers",
            to_fields=["customer_id"],
            nullable=True,
        )
        assert fp_records.to_dict(rel) == fp_records.to_dict(expected)