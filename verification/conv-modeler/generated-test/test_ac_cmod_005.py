# hotdocs-criterion: sha256:f924d1b17e1796178a66e5170747571b6b1a6e0729648a9da15b4fde0a05bca9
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
    ("conversation_participant_conversation_id", "conversation_participant", ["conversation_id"], "conversation", ["conversation_id"], False),
    ("conversation_participant_participant_id", "conversation_participant", ["participant_id"], "participant", ["participant_id"], False),
    ("message_conversation_id", "message", ["conversation_id"], "conversation", ["conversation_id"], False),
    ("message_sender", "message", ["sender"], "participant", ["participant_id"], False),
    ("fact_message_id", "fact", ["message_id"], "message", ["message_id"], True),
    ("entity_participant_id", "entity", ["participant_id"], "participant", ["participant_id"], True),
    ("entity_link_from_entity_key", "entity_link", ["from_entity_key"], "entity", ["entity_key"], False),
    ("entity_link_to_entity_key", "entity_link", ["to_entity_key"], "entity", ["entity_key"], False),
]

EXPECTED_PKS = {
    "conversation": ["conversation_id"],
    "participant": ["participant_id"],
    "conversation_participant": ["conversation_id", "participant_id"],
    "message": ["message_id"],
    "fact": ["fact_id"],
    "entity": ["entity_key"],
    "entity_link": ["from_entity_key", "relation", "to_entity_key"],
}


def _run():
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
    model, batches = result
    return model, batches


def _entities_by_name(model):
    return {field(et, "name"): et for et in field(model, "entity_types")}


def test_ac_cmod_005_nullability():
    model, _ = _run()
    ets = _entities_by_name(model)
    for name in EXPECTED_PKS:
        assert name in ets, name
    seen = set()
    for et in field(model, "entity_types"):
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            seen.add((et_name, f_name))
            expected = (et_name, f_name) in NULLABLE_TRUE
            assert field(f, "nullable") is expected, (et_name, f_name, field(f, "nullable"))
    for pair in NULLABLE_TRUE:
        assert pair in seen, pair


def test_ac_cmod_005_accepted_values():
    model, _ = _run()
    for et in field(model, "entity_types"):
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            av = field(f, "accepted_values")
            if (et_name, f_name) == ("conversation", "medium"):
                assert list(av) == ["email", "chat", "meeting"]
            else:
                assert av is None, (et_name, f_name, av)
    ets = _entities_by_name(model)
    assert "medium" in [field(f, "name") for f in field(ets["conversation"], "fields")]


def test_ac_cmod_005_relationships():
    model, _ = _run()
    actual = [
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
    assert actual == EXPECTED_RELATIONSHIPS


def test_ac_cmod_005_primary_keys():
    model, _ = _run()
    ets = _entities_by_name(model)
    for name, pk in EXPECTED_PKS.items():
        assert list(field(ets[name], "primary_key")) == pk, name