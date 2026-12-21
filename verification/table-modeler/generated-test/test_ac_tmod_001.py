# hotdocs-criterion: sha256:5fc5d99c3bde57a7c61f183000e617c1e1ae71d62d9c276d1b10d3b8cbad0554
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
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_profiler")


def test_ac_tmod_001_build_model_maps_one_profile():
    root = _tool_root()
    table_profiler = _load_table_profiler(root)

    profile = table_profiler.profile_table(
        "customers",
        "sources/customers.csv",
        ["Customer ID", "Email"],
        [["1", "a@x.io"], ["2", None]],
    )

    model = table_modeler.build_model([profile], [], repo_root=str(root))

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