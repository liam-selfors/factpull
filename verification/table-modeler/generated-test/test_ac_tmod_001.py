# hotdocs-criterion: sha256:6f6d35443e86c2f78a3722626392bfa6a5898df22637120ead89d8a3605b9d30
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


def _tool_gen_dir():
    return next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )


def _load_tool_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _tool_gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def test_build_model_maps_profile_to_entity_type(tmp_path):
    # Empty repo_root: no gen/ under it, so build_model loads its
    # dependencies from the tool root, the same files loaded here.
    repo_root = str(tmp_path)
    table_profiler = _load_tool_dependency("table-profiler")
    _load_tool_dependency("fp-records")

    profile = table_profiler.profile_table(
        "customers",
        "sources/customers.csv",
        ["Customer ID", "Email"],
        [["1", "a@x.io"], ["2", None]],
    )

    model = table_modeler.build_model([profile], [], repo_root=repo_root)

    entity_types = list(field(model, "entity_types"))
    assert len(entity_types) == 1
    entity = entity_types[0]
    assert field(entity, "name") == "customers"
    assert field(entity, "description") == "Rows of sources/customers.csv."
    assert list(field(entity, "source_ids")) == ["sources/customers.csv"]
    assert list(field(entity, "primary_key")) == ["customer_id"]

    fields = list(field(entity, "fields"))
    assert [field(f, "name") for f in fields] == ["customer_id", "email"]

    customer_id, email = fields
    assert field(customer_id, "type") == "integer"
    assert field(customer_id, "nullable") is False
    assert field(customer_id, "description") == 'From column "Customer ID".'

    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True

    assert list(field(model, "relationships")) == []