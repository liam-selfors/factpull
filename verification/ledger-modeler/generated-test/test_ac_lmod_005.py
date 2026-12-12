# hotdocs-criterion: sha256:85d86dada273d4323bff56532658e9b1c6d2b07d99d7da467b91d00846a4888c
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _expand(spec):
    out = []
    for names, typ, nullable in spec:
        for n in names.split():
            out.append((n, typ, nullable))
    return out


EXPECTED_FIELDS = {
    "observation": _expand([
        ("observation_id run_id claim_key source_id", "string", False),
        ("message_id", "string", True),
        ("kind entity_type entity_name", "string", False),
        ("attribute value relation target_type target_name", "string", True),
        ("quote location", "string", False),
        ("confidence", "decimal(4,3)", False),
    ]),
    "claim": _expand([
        ("claim_key kind entity_type entity_name", "string", False),
        ("subject target_name current_value", "string", True),
        ("support runs", "bigint", False),
        ("first_seen last_seen", "timestamp_tz", False),
    ]),
    "claim_value": _expand([
        ("claim_key value", "string", False),
        ("observations", "bigint", False),
        ("first_seen last_seen", "timestamp_tz", False),
    ]),
    "discrepancy": _expand([
        ("discrepancy_id kind claim_key status observed_values source_ids suggested_check", "string", False),
        ("opened_at", "timestamp_tz", True),
    ]),
    "discrepancy_observation": _expand([
        ("discrepancy_id observation_id", "string", False),
    ]),
    "audit_event": _expand([
        ("event_id", "string", False),
        ("occurred_at", "timestamp_tz", False),
        ("discrepancy_id action actor", "string", False),
        ("note value fingerprint", "string", True),
    ]),
    "open_discrepancy": _expand([
        ("discrepancy_id kind entity_type entity_name", "string", False),
        ("subject target_name current_value", "string", True),
        ("observed_values", "string", False),
        ("support runs", "bigint", False),
        ("suggested_check evidence", "string", False),
        ("opened_at", "timestamp_tz", True),
    ]),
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
    return {field(e, "name"): e for e in field(model, "entity_types")}


def test_ac_lmod_005_fields():
    entities = _entities_by_name(_model())
    for name, expected in EXPECTED_FIELDS.items():
        assert name in entities, name
        actual = [
            (field(f, "name"), field(f, "type"), bool(field(f, "nullable")))
            for f in field(entities[name], "fields")
        ]
        assert actual == expected, name


def test_ac_lmod_005_primary_keys():
    entities = _entities_by_name(_model())
    for name, key in EXPECTED_KEYS.items():
        assert name in entities, name
        assert list(field(entities[name], "primary_key")) == key, name


def test_ac_lmod_005_accepted_values():
    entities = _entities_by_name(_model())
    with_values = {}
    for ename, e in entities.items():
        for f in field(e, "fields"):
            av = field(f, "accepted_values")
            if av is not None:
                with_values[(ename, field(f, "name"))] = list(av)
    assert set(with_values) == {("discrepancy", "kind"), ("discrepancy", "status")}
    assert with_values[("discrepancy", "kind")] == [
        "unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction",
    ]