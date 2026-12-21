# hotdocs-criterion: sha256:94297fbd853e93ac26505fe9dd0a717cb88dc6ea62c8e08c1e7eeabf2fba3302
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


def _load_table_profiler(tool_root):
    base = tool_root / "gen" / "table-profiler"
    flat = base / "table_profiler.py"
    path = flat if flat.is_file() else base / "table_profiler" / "__init__.py"
    existing = sys.modules.get("table_profiler")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_profiler")


def test_ac_tmod_002_surrogate_key_inserted_first_and_primary_key():
    tool_root = _tool_root()
    repo_root = str(tool_root)
    table_profiler = _load_table_profiler(tool_root)

    profile = table_profiler.profile_table(
        "events",
        "sources/events.csv",
        ["what", "events_key"],
        [["a", "x"], ["a", "x"]],
    )
    assert list(field(profile, "primary_key")) == []

    model = table_modeler.build_model([profile], [], repo_root=repo_root)

    entity_types = list(field(model, "entity_types"))
    events = [e for e in entity_types if field(e, "name") == "events"]
    assert len(events) == 1
    entity = events[0]

    fields = list(field(entity, "fields"))
    assert [field(f, "name") for f in fields] == [
        "events_key_2",
        "what",
        "events_key",
    ]

    first = fields[0]
    assert field(first, "type") == "bigint"
    assert field(first, "nullable") is False
    assert field(first, "description") == "Row number in the source, from 1."

    assert list(field(entity, "primary_key")) == ["events_key_2"]

    assert table_modeler.surrogate_key_name("orders", repo_root=repo_root) == "orders_key"