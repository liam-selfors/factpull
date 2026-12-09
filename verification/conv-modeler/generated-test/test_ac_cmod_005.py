# hotdocs-criterion: sha256:e8659705d2a2fca1177e7e943c5411008c67adc88e9487b2f417e49f3dedb179
import types
from pathlib import Path

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


NULLABLE_TRUE = {
    ("conversation", "title"),
    ("conversation", "started_at"),
    ("participant", "email"),
    ("participant", "handle"),
    ("message", "sent_at"),
    ("message", "start_seconds"),
    ("message", "end_seconds"),
    ("message", "reply_to"),
    ("message", "location"),
    ("fact", "attribute"),
    ("fact", "value"),
    ("fact", "value_type"),
    ("fact", "relation"),
    ("fact", "target_type"),
    ("fact", "target_name"),
    ("fact", "message_id"),
    ("entity", "participant_id"),
}

EXPECTED_RELATIONSHIPS = [
    ("conversation_participant_conversation_id", "conversation_participant", ["conversation_id"], "conversation", ["conversation_id"], False),
    ("conversation_participant_participant_id", "conversation_participant", ["participant_id"], "participant", ["participant_id"], False),
    ("message_conversation_id", "message", ["conversation_id"], "conversation", ["conversation_id"], False),
    ("message_sender", "message", ["sender"], "participant", ["participant_id"], False),
    ("fact_message_id", "fact", ["message_id"], "message", ["message_id"], True),
    ("entity_participant_id", "entity", ["participant_id"], "participant", ["participant_id"], True),
    ("entity_link_from_entity_key", "entity_link", ["from_entity_key"], "entity", ["entity_key"], False),
    ("entity_link_to_entity_key", "entity_link", ["to_entity_key"], "entity", ["entity_key"], False),
]

EXPECTED_PRIMARY_KEYS = {
    "conversation": ["conversation_id"],
    "participant": ["participant_id"],
    "conversation_participant": ["conversation_id", "participant_id"],
    "message": ["message_id"],
    "fact": ["fact_id"],
    "entity": ["entity_key"],
    "entity_link": ["from_entity_key", "relation", "to_entity_key"],
}


def _model():
    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="chat",
        title=None,
        started_at=None,
        participants=[],
        messages=[],
    )
    result = conv_modeler.model_conversations([c1], [], repo_root=_tool_root())
    model, _batches = result
    return model


def test_nullability_of_every_field():
    model = _model()
    entity_types = list(field(model, "entity_types"))
    names = [field(et, "name") for et in entity_types]
    for fixed in EXPECTED_PRIMARY_KEYS:
        assert fixed in names
    seen_true = set()
    for et in entity_types:
        et_name = field(et, "name")
        for f in field(et, "fields"):
            fname = field(f, "name")
            nullable = field(f, "nullable")
            if (et_name, fname) in NULLABLE_TRUE:
                assert nullable is True, (et_name, fname)
                seen_true.add((et_name, fname))
            else:
                assert nullable is False, (et_name, fname)
    assert seen_true == NULLABLE_TRUE


def test_accepted_values():
    model = _model()
    for et in field(model, "entity_types"):
        et_name = field(et, "name")
        for f in field(et, "fields"):
            fname = field(f, "name")
            av = field(f, "accepted_values")
            if (et_name, fname) == ("conversation", "medium"):
                assert av is not None
                assert list(av) == ["email", "chat", "meeting"]
            else:
                assert av is None, (et_name, fname)


def test_relationships_exact_in_order():
    model = _model()
    rels = [
        (
            field(r, "name"),
            field(r, "from_entity"),
            list(field(r, "from_fields")),
            field(r, "to_entity"),
            list(field(r, "to_fields")),
            field(r, "nullable"),
        )
        for r in field(model, "relationships")
    ]
    assert rels == EXPECTED_RELATIONSHIPS
    for r in rels:
        assert r[5] is True or r[5] is False


def test_primary_keys():
    model = _model()
    pks = {
        field(et, "name"): list(field(et, "primary_key"))
        for et in field(model, "entity_types")
    }
    for name, pk in EXPECTED_PRIMARY_KEYS.items():
        assert pks[name] == pk, name