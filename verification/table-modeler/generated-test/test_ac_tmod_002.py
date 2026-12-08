# hotdocs-criterion: sha256:b66bc37d39f09d59055bf5adb1167fe3f6a5bd36989ef3dd7af42cb626cd14f1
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


def _dependency_path(root, slug, module_name):
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_dependency(root, slug, module_name):
    path = _dependency_path(root, slug, module_name).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_ac_tmod_002_surrogate_key_inserted_first_and_is_primary_key():
    root = _tool_root()
    table_profiler = _load_dependency(root, "table-profiler", "table_profiler")

    profile = table_profiler.profile_table(
        "events",
        "sources/events.csv",
        ["what", "events_key"],
        [["a", "x"], ["a", "x"]],
    )
    assert list(field(profile, "primary_key")) == []

    model = table_modeler.build_model([profile], [], repo_root=str(root))

    entities = [
        e for e in field(model, "entity_types") if field(e, "name") == "events"
    ]
    assert len(entities) == 1
    entity = entities[0]

    fields = list(field(entity, "fields"))
    names = [field(f, "name") for f in fields]
    assert names == ["events_key_2", "what", "events_key"]

    first = fields[0]
    assert field(first, "type") == "bigint"
    assert field(first, "nullable") is False
    assert field(first, "description") == "Row number in the source, from 1."

    assert list(field(entity, "primary_key")) == ["events_key_2"]

    assert table_modeler.surrogate_key_name("orders") == "orders_key"