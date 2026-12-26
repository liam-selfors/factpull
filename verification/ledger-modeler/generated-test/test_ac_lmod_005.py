# hotdocs-criterion: sha256:ce573f4505f9f65605a139129b635e569439017320e10233ed0ab018a644de29
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def S(names, nullable, typ="string"):
    return [(n.strip(), typ, nullable) for n in names.split(",")]


EXPECTED_FIELDS = {
    "observation": (
        S("observation_id, run_id, claim_key, source_id", False)
        + S("message_id", True)
        + S("kind, entity_type, entity_name", False)
        + S("attribute, value, relation, target_type, target_name", True)
        + S("quote, location", False)
        + S("confidence", False, "decimal(4,3)")
        + S("claim_id, stated_value, correction_id, entered_by", True)
    ),
    "claim": (
        S("claim_key, kind, entity_type, entity_name", False)
        + S("subject, target_name, current_value", True)
        + S("support, runs", False, "bigint")
        + S("first_seen, last_seen", False, "timestamp_tz")
        + S("claim_id, group_id", True)
        + S("entered", False, "bigint")
    ),
    "claim_value": (
        S("claim_key, value", False)
        + S("observations", False, "bigint")
        + S("first_seen, last_seen", False, "timestamp_tz")
    ),
    "discrepancy": (
        S("discrepancy_id, kind, claim_key, status, observed_values, source_ids, suggested_check", False)
        + S("opened_at", True, "timestamp_tz")
    ),
    "discrepancy_observation": S("discrepancy_id, observation_id", False),
    "audit_event": (
        S("event_id", False)
        + S("occurred_at", False, "timestamp_tz")
        + S("discrepancy_id, action, actor", False)
        + S("note, value, fingerprint", True)
    ),
    "open_discrepancy": (
        S("discrepancy_id, kind, entity_type, entity_name", False)
        + S("subject, target_name, current_value", True)
        + S("observed_values", False)
        + S("support, runs", False, "bigint")
        + S("suggested_check, evidence", False)
        + S("opened_at", True, "timestamp_tz")
    ),
    "claim_join": S(
        "observation_id, matched_observation_id, claim_id, claim_key, wording, "
        "matched_wording, quote, matched_quote",
        False,
    ),
    "claim_veto": (
        S("claim_key, other_claim_key, rule", False)
        + S("confidence", False, "double")
    ),
}

EXPECTED_KEYS = {
    "observation": ["observation_id"],
    "claim": ["claim_key"],
    "discrepancy": ["discrepancy_id"],
    "audit_event": ["event_id"],
    "open_discrepancy": ["discrepancy_id"],
    "claim_join": ["observation_id"],
    "claim_veto": ["claim_key", "other_claim_key"],
}

EXPECTED_ACCEPTED = {
    ("discrepancy", "kind"): [
        "unstable", "value_conflict", "superseded", "low_support",
        "dropped", "contradiction", "cross_source", "correction_conflict",
    ],
    ("discrepancy", "status"): ["open", "accepted", "resolved"],
    ("claim_veto", "rule"): ["cooccur", "kind", "quote"],
}


def _run():
    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    result = ledger_modeler.model_ledger(ledger, detection)
    model, batches = result
    entities = {field(e, "name"): e for e in field(model, "entity_types")}
    return entities


def test_ac_lmod_005_fields_keys_accepted_values():
    entities = _run()

    for name, expected in EXPECTED_FIELDS.items():
        assert name in entities, name
        actual = [
            (field(f, "name"), field(f, "type"), field(f, "nullable"))
            for f in field(entities[name], "fields")
        ]
        assert actual == expected, name

    for name, key in EXPECTED_KEYS.items():
        assert list(field(entities[name], "primary_key")) == key, name

    for name, entity in entities.items():
        for f in field(entity, "fields"):
            av = field(f, "accepted_values")
            k = (name, field(f, "name"))
            if k in EXPECTED_ACCEPTED:
                assert list(av) == EXPECTED_ACCEPTED[k], k
            else:
                assert not av, k