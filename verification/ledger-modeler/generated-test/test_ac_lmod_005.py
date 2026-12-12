# hotdocs-criterion: sha256:b72f49b02b2c82b269753436d6c8eb37204b90b1b32df13c2bedcd8ba362ae49
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


S = "string"
B = "bigint"
T = "timestamp_tz"

EXPECTED_FIELDS = {
    "observation": [
        ("observation_id", S, False),
        ("run_id", S, False),
        ("claim_key", S, False),
        ("source_id", S, False),
        ("message_id", S, True),
        ("kind", S, False),
        ("entity_type", S, False),
        ("entity_name", S, False),
        ("attribute", S, True),
        ("value", S, True),
        ("relation", S, True),
        ("target_type", S, True),
        ("target_name", S, True),
        ("quote", S, False),
        ("location", S, False),
        ("confidence", "decimal(4,3)", False),
    ],
    "claim": [
        ("claim_key", S, False),
        ("kind", S, False),
        ("entity_type", S, False),
        ("entity_name", S, False),
        ("subject", S, True),
        ("target_name", S, True),
        ("current_value", S, True),
        ("support", B, False),
        ("runs", B, False),
        ("first_seen", T, False),
        ("last_seen", T, False),
    ],
    "claim_value": [
        ("claim_key", S, False),
        ("value", S, False),
        ("observations", B, False),
        ("first_seen", T, False),
        ("last_seen", T, False),
    ],
    "discrepancy": [
        ("discrepancy_id", S, False),
        ("kind", S, False),
        ("claim_key", S, False),
        ("status", S, False),
        ("observed_values", S, False),
        ("source_ids", S, False),
        ("suggested_check", S, False),
        ("opened_at", T, True),
    ],
    "discrepancy_observation": [
        ("discrepancy_id", S, False),
        ("observation_id", S, False),
    ],
    "audit_event": [
        ("event_id", S, False),
        ("occurred_at", T, False),
        ("discrepancy_id", S, False),
        ("action", S, False),
        ("actor", S, False),
        ("note", S, True),
        ("value", S, True),
        ("fingerprint", S, True),
    ],
    "open_discrepancy": [
        ("discrepancy_id", S, False),
        ("kind", S, False),
        ("entity_type", S, False),
        ("entity_name", S, False),
        ("subject", S, True),
        ("target_name", S, True),
        ("current_value", S, True),
        ("observed_values", S, False),
        ("support", B, False),
        ("runs", B, False),
        ("suggested_check", S, False),
        ("evidence", S, False),
        ("opened_at", T, True),
    ],
}

EXPECTED_KEYS = {
    "observation": ["observation_id"],
    "claim": ["claim_key"],
    "discrepancy": ["discrepancy_id"],
    "audit_event": ["event_id"],
    "open_discrepancy": ["discrepancy_id"],
}

DISCREPANCY_KINDS = [
    "unstable",
    "value_conflict",
    "superseded",
    "low_support",
    "dropped",
    "contradiction",
    "cross_source",
]


def _model(tmp_path):
    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(tmp_path))
    model, _batches = result
    entities = {}
    for et in field(model, "entity_types"):
        entities[field(et, "name")] = et
    return entities


def test_fields_per_entity_type(tmp_path):
    entities = _model(tmp_path)
    for name, expected in EXPECTED_FIELDS.items():
        assert name in entities, name
        actual = [
            (field(f, "name"), field(f, "type"), bool(field(f, "nullable")))
            for f in field(entities[name], "fields")
        ]
        assert actual == expected, name


def test_primary_keys(tmp_path):
    entities = _model(tmp_path)
    for name, expected in EXPECTED_KEYS.items():
        assert list(field(entities[name], "primary_key")) == expected, name


def test_accepted_values(tmp_path):
    entities = _model(tmp_path)
    with_values = []
    for name, et in entities.items():
        for f in field(et, "fields"):
            av = field(f, "accepted_values")
            if av is not None:
                with_values.append((name, field(f, "name")))
    assert sorted(with_values) == [("discrepancy", "kind"), ("discrepancy", "status")]
    disc_fields = {field(f, "name"): f for f in field(entities["discrepancy"], "fields")}
    assert list(field(disc_fields["kind"], "accepted_values")) == DISCREPANCY_KINDS
    assert field(disc_fields["status"], "accepted_values")