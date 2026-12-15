# hotdocs-criterion: sha256:46142473c0c3badfdc1b226e77b6f8c30940ea85dda0b040ed78c6c429d2916f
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


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dep_path(root, slug, module_name):
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_fp_records(root):
    path = _dep_path(root, "fp-records", "fp_records")
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _make_fact(fp, kind, entity_type, entity_name, quote, attribute=None, value=None,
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


def _build_inputs(fp):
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
    c1 = types.SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )
    f1 = _make_fact(fp, "entity", "action_item", "Prepare plan", "Fred owns the plan")
    f2 = _make_fact(fp, "attribute", "action_item", "prepare plan", "due June 1",
                    attribute="Due Date", value="June 1", value_type="date")
    f3 = _make_fact(fp, "relationship", "action_item", "Prepare plan", "Fred owns",
                    relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _make_fact(fp, "entity", "person", "Fred", "Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]
    return [c1], facts


def _run():
    root = _tool_root()
    fp = _load_fp_records(root)
    conversations, facts = _build_inputs(fp)
    result = conv_modeler.model_conversations(
        conversations, facts, reserved=["action_item"], repo_root=str(root)
    )
    model, batches = result
    return model, batches


def _entity(model, name):
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("entity type not found: " + repr(name))


def _fields_summary(et):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(et, "fields")
    ]


def test_entity_type_names_in_order():
    model, _ = _run()
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names == [
        "conversation",
        "participant",
        "conversation_participant",
        "message",
        "fact",
        "entity",
        "entity_link",
        "action_item_2",
        "person",
    ]


def test_message_fields_and_key():
    model, _ = _run()
    msg = _entity(model, "message")
    assert _fields_summary(msg) == [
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
    assert list(field(msg, "primary_key")) == ["message_id"]


def test_typed_action_item_table():
    model, _ = _run()
    ai = _entity(model, "action_item_2")
    assert _fields_summary(ai) == [
        ("entity_key", "bigint", False),
        ("name", "string", False),
        ("due_date", "string", True),
    ]
    assert list(field(ai, "primary_key")) == ["entity_key"]


def test_relationships_include_sender_and_typed_key():
    model, _ = _run()
    rels = {field(r, "name"): r for r in field(model, "relationships")}
    assert "message_sender" in rels
    ms = rels["message_sender"]
    assert field(ms, "from_entity") == "message"
    assert list(field(ms, "from_fields")) == ["sender"]
    assert field(ms, "to_entity") == "participant"
    assert list(field(ms, "to_fields")) == ["participant_id"]

    assert "action_item_2_entity_key" in rels
    ak = rels["action_item_2_entity_key"]
    assert field(ak, "from_entity") == "action_item_2"
    assert list(field(ak, "from_fields")) == ["entity_key"]
    assert field(ak, "to_entity") == "entity"
    assert list(field(ak, "to_fields")) == ["entity_key"]


def test_table_name_normalization():
    assert conv_modeler.table_name("Action Item") == "action_item"
    assert conv_modeler.table_name("2nd-try") == "t_2nd_try"
    assert conv_modeler.table_name("__") == "unnamed"
    assert conv_modeler.table_name("risk") == "risk"