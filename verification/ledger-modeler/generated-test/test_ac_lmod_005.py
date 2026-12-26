# hotdocs-criterion: sha256:12927e3f19d547cbdba54ace61f02f62038e5bad4bee23ab585c5f34d236f72f
import types
from pathlib import Path

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    gen = next(p for p in Path(ledger_modeler.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _spec(groups):
    out = []
    for names, typ, nullable in groups:
        for n in names:
            out.append((n, typ, nullable))
    return out


EXPECTED_FIELDS = {
    "observation": _spec([
        (["observation_id", "run_id", "claim_key", "source_id"], "string", False),
        (["message_id"], "string", True),
        (["kind", "entity_type", "entity_name"], "string", False),
        (["attribute", "value", "relation", "target_type", "target_name"], "string", True),
        (["quote", "location"], "string", False),
        (["confidence"], "decimal(4,3)", False),
        (["claim_id"], "string", True),
    ]),
    "claim": _spec([
        (["claim_key", "kind", "entity_type", "entity_name"], "string", False),
        (["subject", "target_name", "current_value"], "string", True),
        (["support", "runs"], "bigint", False),
        (["first_seen", "last_seen"], "timestamp_tz", False),
        (["claim_id", "group_id"], "string", True),
    ]),
    "claim_value": _spec([
        (["claim_key", "value"], "string", False),
        (["observations"], "bigint", False),
        (["first_seen", "last_seen"], "timestamp_tz", False),
    ]),
    "discrepancy": _spec([
        (["discrepancy_id", "kind", "claim_key", "status", "observed_values",
          "source_ids", "suggested_check"], "string", False),
        (["opened_at"], "timestamp_tz", True),
    ]),
    "discrepancy_observation": _spec([
        (["discrepancy_id", "observation_id"], "string", False),
    ]),
    "audit_event": _spec([
        (["event_id"], "string", False),
        (["occurred_at"], "timestamp_tz", False),
        (["discrepancy_id", "action", "actor"], "string", False),
        (["note", "value", "fingerprint"], "string", True),
    ]),
    "open_discrepancy": _spec([
        (["discrepancy_id", "kind", "entity_type", "entity_name"], "string", False),
        (["subject", "target_name", "current_value"], "string", True),
        (["observed_values"], "string", False),
        (["support", "runs"], "bigint", False),
        (["suggested_check", "evidence"], "string", False),
        (["opened_at"], "timestamp_tz", True),
    ]),
    "claim_join": _spec([
        (["observation_id", "matched_observation_id", "claim_id", "claim_key",
          "wording", "matched_wording", "quote", "matched_quote"], "string", False),
    ]),
    "claim_veto": _spec([
        (["claim_key", "other_claim_key", "rule"], "string", False),
        (["confidence"], "double", False),
    ]),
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


def _model():
    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    result = ledger_modeler.model_ledger(ledger, detection, repo_root=_repo_root())
    model, _batches = result
    entities = {field(e, "name"): e for e in field(model, "entity_types")}
    return entities


def test_fields_of_each_entity_type():
    entities = _model()
    for name, expected in EXPECTED_FIELDS.items():
        assert name in entities, name
        actual = [
            (field(f, "name"), field(f, "type"), field(f, "nullable"))
            for f in field(entities[name], "fields")
        ]
        assert actual == expected, name


def test_primary_keys():
    entities = _model()
    for name, key in EXPECTED_KEYS.items():
        assert list(field(entities[name], "primary_key")) == key, name


def test_accepted_values():
    entities = _model()
    with_values = {}
    for ename, ent in entities.items():
        for f in field(ent, "fields"):
            av = field(f, "accepted_values")
            if av is not None:
                with_values[(ename, field(f, "name"))] = list(av)
    assert set(with_values) == {
        ("discrepancy", "kind"),
        ("discrepancy", "status"),
        ("claim_veto", "rule"),
    }
    assert with_values[("discrepancy", "kind")] == [
        "unstable", "value_conflict", "superseded", "low_support",
        "dropped", "contradiction", "cross_source",
    ]
    assert with_values[("claim_veto", "rule")] == ["cooccur", "kind", "quote"]
    assert len(with_values[("discrepancy", "status")]) > 0