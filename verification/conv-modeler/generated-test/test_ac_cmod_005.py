# hotdocs-criterion: sha256:c320d14f23b509d0b6dfc50487fbc48f64484e860a8e3cff8509e1165fb941c6
"""AC-CMOD-005: fixed tables' nullability, accepted values, relationships and keys."""
import types

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


NULLABLE = {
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

RELATIONSHIPS = [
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

PRIMARY_KEYS = {
    "conversation": ["conversation_id"],
    "participant": ["participant_id"],
    "conversation_participant": ["conversation_id", "participant_id"],
    "message": ["message_id"],
    "fact": ["fact_id"],
    "entity": ["entity_key"],
    "entity_link": ["from_entity_key", "relation", "to_entity_key"],
}


def _model(tmp_path):
    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="chat",
        title=None,
        started_at=None,
        participants=[],
        messages=[],
    )
    result = conv_modeler.model_conversations([c1], [], repo_root=str(tmp_path))
    model, _batches = result
    return model


def test_fixed_tables_nullability_accepted_values_relationships_and_keys(tmp_path):
    model = _model(tmp_path)
    entity_types = list(field(model, "entity_types"))
    names = [field(et, "name") for et in entity_types]
    for fixed in conv_modeler.FIXED:
        assert fixed in names

    seen_nullable = set()
    for et in entity_types:
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            nullable = field(f, "nullable")
            expected = (et_name, f_name) in NULLABLE
            assert nullable is expected, (et_name, f_name, nullable)
            if nullable:
                seen_nullable.add((et_name, f_name))

            accepted = field(f, "accepted_values")
            if (et_name, f_name) == ("conversation", "medium"):
                assert list(accepted) == ["email", "chat", "meeting", "document"]
            else:
                assert accepted is None, (et_name, f_name, accepted)
    assert seen_nullable == NULLABLE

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
    assert rels == RELATIONSHIPS
    for rel in rels:
        assert rel[5] is (rel[0] in ("fact_message_id", "entity_participant_id"))

    by_name = {field(et, "name"): et for et in entity_types}
    for et_name, pk in PRIMARY_KEYS.items():
        assert list(field(by_name[et_name], "primary_key")) == pk