# hotdocs-criterion: sha256:6f2ff5bf4e27fe0750126ca45cc0515f8e56aa5e5acbf20b93f1ac4376464dcb
import importlib.util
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


def _tool_gen():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")


def _fp_records():
    base = _tool_gen() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def _fact(fp, kind, entity_type, entity_name, quote, *, attribute=None, value=None,
          value_type=None, relation=None, target_type=None, target_name=None):
    loc = fp.Location(start=0, end=len(quote))
    ev = fp.Evidence(source_id="sources/q.mbox", location=loc, quote=quote, confidence=0.9)
    return fp.Fact(
        kind=kind,
        entity_type=entity_type,
        entity_name=entity_name,
        attribute=attribute,
        value=value,
        value_type=value_type,
        target_type=target_type,
        target_name=target_name,
        relation=relation,
        evidence=ev,
    )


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
    f1 = _fact(fp, "entity", "action_item", "Prepare plan", "Fred owns the plan")
    f2 = _fact(fp, "attribute", "action_item", "prepare plan", "due June 1",
               attribute="Due Date", value="June 1", value_type="date")
    f3 = _fact(fp, "relationship", "action_item", "Prepare plan", "Fred owns",
               relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _fact(fp, "entity", "person", "Fred", "Fred")
    return [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]


def _entity(model, name):
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("no entity type " + repr(name))


def _fields(et):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(et, "fields")
    ]


def test_model_conversations_fixed_and_typed_tables(tmp_path):
    fp = _fp_records()
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(fp), reserved=["action_item"], repo_root=str(tmp_path)
    )
    model, _batches = result

    names = [field(et, "name") for et in field(model, "entity_types")]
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
    r = rels["message_sender"]
    assert field(r, "from_entity") == "message"
    assert list(field(r, "from_fields")) == ["sender"]
    assert field(r, "to_entity") == "participant"
    assert list(field(r, "to_fields")) == ["participant_id"]

    assert "action_item_2_entity_key" in rels
    r = rels["action_item_2_entity_key"]
    assert field(r, "from_entity") == "action_item_2"
    assert list(field(r, "from_fields")) == ["entity_key"]
    assert field(r, "to_entity") == "entity"
    assert list(field(r, "to_fields")) == ["entity_key"]


def test_table_name_normalizes():
    assert conv_modeler.table_name("Action Item") == "action_item"
    assert conv_modeler.table_name("2nd-try") == "t_2nd_try"
    assert conv_modeler.table_name("__") == "unnamed"
    assert conv_modeler.table_name("risk") == "risk"