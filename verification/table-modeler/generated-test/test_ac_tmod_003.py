# hotdocs-criterion: sha256:a4a2e5fdca374fc5d8b55b9bc181c3772cfd00c8a91329b5e6eecb8ee3524e65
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def test_ac_tmod_003_relationships_skip_inclusions_without_profiles(tmp_path):
    # A fresh repo_root with no gen/ directory: every dependency resolves
    # to the tool root's own copy, the same file this test loads.
    repo_root = str(tmp_path)
    table_profiler = _load_dep("table-profiler")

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

    model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

    relationships = list(field(model, "relationships"))
    assert len(relationships) == 1

    rel = relationships[0]
    assert field(rel, "name") == "orders_customer_id"
    assert field(rel, "from_entity") == "orders"
    assert list(field(rel, "from_fields")) == ["customer_id"]
    assert field(rel, "to_entity") == "customers"
    assert list(field(rel, "to_fields")) == ["customer_id"]
    assert field(rel, "nullable") is True