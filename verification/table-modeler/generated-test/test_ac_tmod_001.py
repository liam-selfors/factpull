# hotdocs-criterion: sha256:c1bfe1bcf1a0219f2d86540541cc974579ad17290b1832dc19b3e07b7ac4b6ba
import importlib.util
import sys
from pathlib import Path

import table_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_gen():
    return next(p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen")


def _load_table_profiler():
    base = _tool_gen() / "table-profiler"
    flat = base / "table_profiler.py"
    path = flat if flat.is_file() else base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_profiler")


def _entity(model, name):
    matches = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(matches) == 1, "expected exactly one entity type named " + repr(name)
    return matches[0]


def test_customers_profile_maps_to_one_entity_type(tmp_path):
    table_profiler = _load_table_profiler()
    profile = table_profiler.profile_table(
        "customers",
        "sources/customers.csv",
        ["Customer ID", "Email"],
        [["1", "a@x.io"], ["2", None]],
    )

    model = table_modeler.build_model([profile], [], repo_root=str(tmp_path))

    entity_types = list(field(model, "entity_types"))
    assert len(entity_types) == 1
    entity = entity_types[0]
    assert field(entity, "name") == "customers"
    assert field(entity, "description") == "Rows of customers.csv."
    assert list(field(entity, "source_ids")) == ["sources/customers.csv"]
    assert list(field(entity, "primary_key")) == ["customer_id"]

    fields = list(field(entity, "fields"))
    assert [field(f, "name") for f in fields] == ["customer_id", "email"]

    customer_id = fields[0]
    assert field(customer_id, "type") == "integer"
    assert field(customer_id, "nullable") is False
    assert field(customer_id, "description") == 'From column "Customer ID".'

    email = fields[1]
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True

    assert list(field(model, "relationships")) == []


def test_description_names_file_not_folder(tmp_path):
    table_profiler = _load_table_profiler()
    ext = table_profiler.profile_table("ext", "/Users/me/work/outside/ext.csv", ["id"], [["1"]])
    old = table_profiler.profile_table("old", "C:\\data\\old.csv", ["id"], [["1"]])

    model = table_modeler.build_model([ext, old], [], repo_root=str(tmp_path))

    names = [field(e, "name") for e in field(model, "entity_types")]
    assert names == ["ext", "old"]

    ext_entity = _entity(model, "ext")
    assert field(ext_entity, "description") == "Rows of ext.csv."
    assert list(field(ext_entity, "source_ids")) == ["/Users/me/work/outside/ext.csv"]

    old_entity = _entity(model, "old")
    assert field(old_entity, "description") == "Rows of old.csv."