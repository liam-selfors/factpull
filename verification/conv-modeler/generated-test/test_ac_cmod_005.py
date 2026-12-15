# hotdocs-criterion: sha256:9a64728376b7768fa77eed1f363654a1c17e63178a96be35fd3b89d592356945
import types
from pathlib import Path

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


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


EXPECTED_NULLABLE = {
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


def test_ac_cmod_005_nullability():
    model = _model()
    entity_types = list(field(model, "entity_types"))
    names = [field(e, "name") for e in entity_types]
    for fixed in conv_modeler.FIXED:
        assert fixed in names
    seen_nullable = set()
    for et in entity_types:
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            nullable = field(f, "nullable")
            assert isinstance(nullable, bool), (et_name, f_name, nullable)
            if nullable:
                seen_nullable.add((et_name, f_name))
    assert seen_nullable == EXPECTED_NULLABLE


def test_ac_cmod_005_accepted_values():
    model = _model()
    for et in field(model, "entity_types"):
        et_name = field(et, "name")
        for f in field(et, "fields"):
            f_name = field(f, "name")
            av = field(f, "accepted_values")
            if (et_name, f_name) == ("conversation", "medium"):
                assert av is not None
                assert list(av) == ["email", "chat", "meeting", "document"]
            else:
                assert av is None, (et_name, f_name, av)


def test_ac_cmod_005_relationships():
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
        assert isinstance(r[5], bool)


def test_ac_cmod_005_primary_keys():
    model = _model()
    pks = {}
    for et in field(model, "entity_types"):
        pks[field(et, "name")] = list(field(et, "primary_key"))
    for name, expected in EXPECTED_PKS.items():
        assert name in pks, name
        assert pks[name] == expected, (name, pks[name])