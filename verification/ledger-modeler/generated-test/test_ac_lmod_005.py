# hotdocs-criterion: sha256:39e675617a2113046da0bdfe8307056e1b5c4b1836a367a3389516512bc9203a
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


S = "string"
TS = "timestamp_tz"
BI = "bigint"


def _f(names, typ, nullable):
    return [(n, typ, nullable) for n in names]


EXPECTED_FIELDS = {
    "observation": (
        _f(["observation_id", "run_id", "claim_key", "source_id"], S, False)
        + _f(["message_id"], S, True)
        + _f(["kind", "entity_type", "entity_name"], S, False)
        + _f(["attribute", "value", "relation", "target_type", "target_name"], S, True)
        + _f(["quote", "location"], S, False)
        + _f(["confidence"], "decimal(4,3)", False)
        + _f(["claim_id"], S, True)
    ),
    "claim": (
        _f(["claim_key", "kind", "entity_type", "entity_name"], S, False)
        + _f(["subject", "target_name", "current_value"], S, True)
        + _f(["support", "runs"], BI, False)
        + _f(["first_seen", "last_seen"], TS, False)
        + _f(["claim_id"], S, True)
    ),
    "claim_value": (
        _f(["claim_key", "value"], S, False)
        + _f(["observations"], BI, False)
        + _f(["first_seen", "last_seen"], TS, False)
    ),
    "discrepancy": (
        _f(
            [
                "discrepancy_id",
                "kind",
                "claim_key",
                "status",
                "observed_values",
                "source_ids",
                "suggested_check",
            ],
            S,
            False,
        )
        + _f(["opened_at"], TS, True)
    ),
    "discrepancy_observation": _f(["discrepancy_id", "observation_id"], S, False),
    "audit_event": (
        _f(["event_id"], S, False)
        + _f(["occurred_at"], TS, False)
        + _f(["discrepancy_id", "action", "actor"], S, False)
        + _f(["note", "value", "fingerprint"], S, True)
    ),
    "open_discrepancy": (
        _f(["discrepancy_id", "kind", "entity_type", "entity_name"], S, False)
        + _f(["subject", "target_name", "current_value"], S, True)
        + _f(["observed_values"], S, False)
        + _f(["support", "runs"], BI, False)
        + _f(["suggested_check", "evidence"], S, False)
        + _f(["opened_at"], TS, True)
    ),
    "claim_join": _f(
        [
            "observation_id",
            "matched_observation_id",
            "claim_id",
            "claim_key",
            "wording",
            "matched_wording",
            "quote",
            "matched_quote",
        ],
        S,
        False,
    ),
}

EXPECTED_KEYS = {
    "observation": ["observation_id"],
    "claim": ["claim_key"],
    "discrepancy": ["discrepancy_id"],
    "audit_event": ["event_id"],
    "open_discrepancy": ["discrepancy_id"],
    "claim_join": ["observation_id"],
}

EXPECTED_KIND_VALUES = [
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
    model = result[0]
    return {field(e, "name"): e for e in field(model, "entity_types")}


def test_fields_of_each_entity_type(tmp_path):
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
    for name, key in EXPECTED_KEYS.items():
        assert list(field(entities[name], "primary_key")) == key, name


def test_only_discrepancy_kind_and_status_have_accepted_values(tmp_path):
    entities = _model(tmp_path)
    with_values = []
    for ename, entity in entities.items():
        for f in field(entity, "fields"):
            av = field(f, "accepted_values")
            if av:
                with_values.append((ename, field(f, "name")))
    assert sorted(with_values) == [("discrepancy", "kind"), ("discrepancy", "status")]
    kind = next(
        f for f in field(entities["discrepancy"], "fields") if field(f, "name") == "kind"
    )
    assert list(field(kind, "accepted_values")) == EXPECTED_KIND_VALUES