# hotdocs-criterion: sha256:4ab8d5fae7bb570109fd9ef1947f4a70543588722107edf3ba287fb556bd425d
import types

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    ("conversation_participant_conversation_id", "conversation_participant", ["conversation_id"],
     "conversation", ["conversation_id"], False),
    ("conversation_participant_participant_id", "conversation_participant", ["participant_id"],
     "participant", ["participant_id"], False),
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
    result = conv_modeler.model_conversations([c1], [])
    model, _batches = result
    return model


def test_ac_cmod_005_fixed_tables_schema():
    model = _model()
    entity_types = list(field(model, "entity_types"))
    names = [field(et, "name") for et in entity_types]
    for name in EXPECTED_PRIMARY_KEYS:
        assert name in names, name

    seen_nullable_true = set()
    for et in entity_types:
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            nullable = field(f, "nullable")
            expected = (et_name, f_name) in NULLABLE_TRUE
            assert nullable is expected, (et_name, f_name, nullable)
            if nullable:
                seen_nullable_true.add((et_name, f_name))

            accepted = field(f, "accepted_values")
            if (et_name, f_name) == ("conversation", "medium"):
                assert list(accepted) == ["email", "chat", "meeting", "document"]
            else:
                assert accepted is None, (et_name, f_name, accepted)
    assert seen_nullable_true == NULLABLE_TRUE

    # conversation.medium must exist
    conv = next(et for et in entity_types if field(et, "name") == "conversation")
    assert "medium" in [field(f, "name") for f in field(conv, "fields")]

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

    for et in entity_types:
        et_name = field(et, "name")
        if et_name in EXPECTED_PRIMARY_KEYS:
            assert list(field(et, "primary_key")) == EXPECTED_PRIMARY_KEYS[et_name], et_name