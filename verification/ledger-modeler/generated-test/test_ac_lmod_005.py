# hotdocs-criterion: sha256:4e6c617228127e7de06655a376a2ad736710d03f07cbef4c3a2ca3202256b02f
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


S = "string"
TS = "timestamp_tz"
BI = "bigint"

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
        ("support", BI, False),
        ("runs", BI, False),
        ("first_seen", TS, False),
        ("last_seen", TS, False),
    ],
    "claim_value": [
        ("claim_key", S, False),
        ("value", S, False),
        ("observations", BI, False),
        ("first_seen", TS, False),
        ("last_seen", TS, False),
    ],
    "discrepancy": [
        ("discrepancy_id", S, False),
        ("kind", S, False),
        ("claim_key", S, False),
        ("status", S, False),
        ("observed_values", S, False),
        ("source_ids", S, False),
        ("suggested_check", S, False),
        ("opened_at", TS, True),
    ],
    "discrepancy_observation": [
        ("discrepancy_id", S, False),
        ("observation_id", S, False),
    ],
    "audit_event": [
        ("event_id", S, False),
        ("occurred_at", TS, False),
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
        ("support", BI, False),
        ("runs", BI, False),
        ("suggested_check", S, False),
        ("evidence", S, False),
        ("opened_at", TS, True),
    ],
}

EXPECTED_KEYS = {
    "observation": ["observation_id"],
    "claim": ["claim_key"],
    "discrepancy": ["discrepancy_id"],
    "audit_event": ["event_id"],
    "open_discrepancy": ["discrepancy_id"],
}


def _model():
    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    result = ledger_modeler.model_ledger(ledger, detection)
    model, _batches = result
    return model


def _entities_by_name(model):
    entities = field(model, "entity_types")
    by_name = {}
    for e in entities:
        by_name[field(e, "name")] = e
    return by_name


def test_fields_names_types_nullability():
    by_name = _entities_by_name(_model())
    for name, expected in EXPECTED_FIELDS.items():
        assert name in by_name, name
        actual = [
            (field(f, "name"), field(f, "type"), bool(field(f, "nullable")))
            for f in field(by_name[name], "fields")
        ]
        assert actual == expected, name


def test_primary_keys():
    by_name = _entities_by_name(_model())
    for name, key in EXPECTED_KEYS.items():
        assert name in by_name, name
        assert list(field(by_name[name], "primary_key")) == key, name


def test_only_discrepancy_kind_and_status_have_accepted_values():
    by_name = _entities_by_name(_model())
    with_values = {}
    for ename, e in by_name.items():
        for f in field(e, "fields"):
            av = field(f, "accepted_values")
            if av is not None:
                with_values[(ename, field(f, "name"))] = list(av)
    assert set(with_values) == {("discrepancy", "kind"), ("discrepancy", "status")}
    assert with_values[("discrepancy", "kind")] == [
        "unstable", "value_conflict", "superseded", "low_support",
    ]
    assert with_values[("discrepancy", "status")] == ["open", "accepted", "resolved"]