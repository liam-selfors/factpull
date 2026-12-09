# hotdocs-criterion: sha256:e9b587883766534e3820657a5948df8844ad86375821ff3b41c9e8695da13cb1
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


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fp_records():
    root = _tool_root()
    base = root / "gen" / "fp-records"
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
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]
    return [c1], facts


def _run():
    fp = _fp_records()
    conversations, facts = _build_inputs(fp)
    model, batches = conv_modeler.model_conversations(
        conversations, facts, reserved=["action_item"], repo_root=str(_tool_root())
    )
    return model, batches


def _entity(model, name):
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("entity type not found: " + name)


def test_entity_type_names_in_order():
    model, _ = _run()
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names == [
        "conversation", "participant", "conversation_participant", "message",
        "fact", "entity", "entity_link", "action_item_2", "person",
    ]


def test_message_fields_and_key():
    model, _ = _run()
    msg = _entity(model, "message")
    got = [(field(f, "name"), field(f, "type"), bool(field(f, "nullable")))
           for f in field(msg, "fields")]
    assert got == [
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
    got = [(field(f, "name"), field(f, "type"), bool(field(f, "nullable")))
           for f in field(ai, "fields")]
    assert got == [
        ("entity_key", "bigint", False),
        ("name", "string", False),
        ("due_date", "string", True),
    ]
    assert list(field(ai, "primary_key")) == ["entity_key"]


def test_relationships_include_sender_and_typed_key():
    model, _ = _run()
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


def test_table_name_normalization():
    assert conv_modeler.table_name("Action Item") == "action_item"
    assert conv_modeler.table_name("2nd-try") == "t_2nd_try"
    assert conv_modeler.table_name("__") == "unnamed"
    assert conv_modeler.table_name("risk") == "risk"