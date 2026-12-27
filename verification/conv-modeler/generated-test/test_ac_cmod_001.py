# hotdocs-criterion: sha256:627216daf2b5c0038553b4d8862719226440f18248a2987f75b734548fdd585e
"""AC-CMOD-001: fixed tables, a typed table and table_name normalization."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import conv_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dependency_path(slug, repo_root):
    module_name = slug.replace("-", "_")
    local = Path(repo_root) / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _fp_records():
    path = _dependency_path("fp-records", os.getcwd()).resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def _conversation():
    ada = types.SimpleNamespace(
        participant_id="ada@x", display_name="Ada Lovelace", email="ada@x", handle=None
    )
    m1 = types.SimpleNamespace(
        message_id="m1", sender="ada@x", sent_at="2025-03-01T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 1", text="Fred owns the plan, due June 1.",
    )
    m2 = types.SimpleNamespace(
        message_id="m2", sender="bo@x", sent_at=None,
        start_seconds=1.5, end_seconds=3.0, reply_to="m1",
        location="message 2", text="OK",
    )
    return types.SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def _facts(fp):
    def ev(quote):
        return fp.Evidence(
            source_id="sources/q.mbox",
            location=fp.Location(start=0, end=len(quote)),
            quote=quote,
            confidence=0.9,
        )

    f1 = fp.Fact(kind="entity", entity_type="action_item", entity_name="Prepare plan",
                 evidence=ev("Fred owns the plan"))
    f2 = fp.Fact(kind="attribute", entity_type="action_item", entity_name="prepare plan",
                 attribute="Due Date", value="June 1", value_type="date",
                 evidence=ev("due June 1"))
    f3 = fp.Fact(kind="relationship", entity_type="action_item", entity_name="Prepare plan",
                 relation="owned_by", target_type="person", target_name="Ada Lovelace",
                 evidence=ev("Fred owns"))
    f4 = fp.Fact(kind="entity", entity_type="person", entity_name="Fred",
                 evidence=ev("Fred"))
    return [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]


def _entity(model, name):
    matches = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def _fields(entity):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(entity, "fields")
    ]


def test_model_conversations_fixed_and_typed_tables():
    fp = _fp_records()
    model, batches = conv_modeler.model_conversations(
        [_conversation()], _facts(fp), reserved=["action_item"]
    )

    names = [field(e, "name") for e in field(model, "entity_types")]
    assert names == [
        "conversation", "participant", "conversation_participant", "message",
        "fact", "entity", "entity_link", "action_item_2", "person",
    ]

    message = _entity(model, "message")
    assert _fields(message) == [
        ("message_id", "string", False),
        ("conversation_id", "string", False),
        ("sender", "string", False),
        ("sent_at", "timestamp_tz", True),
        ("start_seconds", "decimal(12,3)", True),
        ("end_seconds", "decimal(12,3)", True),
        ("reply_to", "string", True),
        ("location", "string", True),
        ("text", "string", False),
    ]
    assert list(field(message, "primary_key")) == ["message_id"]

    action = _entity(model, "action_item_2")
    assert _fields(action) == [
        ("entity_key", "bigint", False),
        ("name", "string", False),
        ("due_date", "string", True),
    ]
    assert list(field(action, "primary_key")) == ["entity_key"]

    rels = {field(r, "name"): r for r in field(model, "relationships")}
    assert "message_sender" in rels
    sender = rels["message_sender"]
    assert field(sender, "from_entity") == "message"
    assert list(field(sender, "from_fields")) == ["sender"]
    assert field(sender, "to_entity") == "participant"
    assert list(field(sender, "to_fields")) == ["participant_id"]

    assert "action_item_2_entity_key" in rels
    ak = rels["action_item_2_entity_key"]
    assert field(ak, "from_entity") == "action_item_2"
    assert list(field(ak, "from_fields")) == ["entity_key"]
    assert field(ak, "to_entity") == "entity"
    assert list(field(ak, "to_fields")) == ["entity_key"]


def test_table_name_normalizes():
    assert conv_modeler.table_name("Action Item") == "action_item"
    assert conv_modeler.table_name("2nd-try") == "t_2nd_try"
    assert conv_modeler.table_name("__") == "unnamed"
    assert conv_modeler.table_name("risk") == "risk"