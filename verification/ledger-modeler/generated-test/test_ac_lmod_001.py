# hotdocs-criterion: sha256:cba50b4f68fce462ce5075d0c2c90f7eaf2a9d223cde38a024721e74dcec75f0
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run(run_id, source_id):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-09T10:00:00Z",
    }


def _build():
    ledger = types.SimpleNamespace(
        runs=[_run("r1", "s2"), _run("r2", "s1")],
        observations=[],
        events=[],
    )
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    return ledger_modeler.model_ledger(
        ledger, detection, reserved=["claim", "audit_event_2"]
    )


def _entity(model, name):
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("no entity type " + repr(name))


def _field_of(et, name):
    for f in field(et, "fields"):
        if field(f, "name") == name:
            return f
    raise AssertionError("no field " + repr(name))


def test_ac_lmod_001_model_tables_keys_relationships_and_batches():
    result = _build()
    model, batches = result[0], result[1]

    expected_names = [
        "extraction_run",
        "observation",
        "claim_2",
        "claim_value",
        "discrepancy",
        "discrepancy_observation",
        "audit_event",
        "open_discrepancy",
        "claim_join",
    ]
    entity_types = list(field(model, "entity_types"))
    assert [field(et, "name") for et in entity_types] == expected_names
    for et in entity_types:
        assert list(field(et, "source_ids")) == ["s1", "s2"]

    # extraction_run
    er = _entity(model, "extraction_run")
    er_fields = list(field(er, "fields"))
    assert [(field(f, "name"), field(f, "type")) for f in er_fields] == [
        ("run_id", "string"),
        ("kind", "string"),
        ("source_id", "string"),
        ("content_hash", "string"),
        ("model_name", "string"),
        ("prompt_version", "string"),
        ("pass_no", "bigint"),
        ("output_digest", "string"),
        ("started_at", "timestamp_tz"),
    ]
    for f in er_fields:
        assert field(f, "nullable") is False
    assert list(field(er, "primary_key")) == ["run_id"]

    # keys
    assert list(field(_entity(model, "claim_value"), "primary_key")) == [
        "claim_key",
        "value",
    ]
    assert list(
        field(_entity(model, "discrepancy_observation"), "primary_key")
    ) == ["discrepancy_id", "observation_id"]

    # discrepancy
    disc = _entity(model, "discrepancy")
    status = _field_of(disc, "status")
    assert list(field(status, "accepted_values")) == ["open", "accepted", "resolved"]
    assert field(_field_of(disc, "opened_at"), "nullable") is True

    # open_discrepancy
    od = _entity(model, "open_discrepancy")
    assert [field(f, "name") for f in field(od, "fields")] == [
        "discrepancy_id",
        "kind",
        "entity_type",
        "entity_name",
        "subject",
        "target_name",
        "current_value",
        "observed_values",
        "support",
        "runs",
        "suggested_check",
        "evidence",
        "opened_at",
    ]

    # relationships
    expected_rels = [
        ("observation_run_id", "observation", ["run_id"], "extraction_run", ["run_id"]),
        ("claim_value_claim_key", "claim_value", ["claim_key"], "claim_2", ["claim_key"]),
        ("discrepancy_claim_key", "discrepancy", ["claim_key"], "claim_2", ["claim_key"]),
        (
            "discrepancy_observation_discrepancy_id",
            "discrepancy_observation",
            ["discrepancy_id"],
            "discrepancy",
            ["discrepancy_id"],
        ),
        (
            "discrepancy_observation_observation_id",
            "discrepancy_observation",
            ["observation_id"],
            "observation",
            ["observation_id"],
        ),
        (
            "open_discrepancy_discrepancy_id",
            "open_discrepancy",
            ["discrepancy_id"],
            "discrepancy",
            ["discrepancy_id"],
        ),
        (
            "claim_join_observation_id",
            "claim_join",
            ["observation_id"],
            "observation",
            ["observation_id"],
        ),
        (
            "claim_join_matched_observation_id",
            "claim_join",
            ["matched_observation_id"],
            "observation",
            ["observation_id"],
        ),
    ]
    rels = list(field(model, "relationships"))
    actual_rels = [
        (
            field(r, "name"),
            field(r, "from_entity"),
            list(field(r, "from_fields")),
            field(r, "to_entity"),
            list(field(r, "to_fields")),
        )
        for r in rels
    ]
    assert actual_rels == expected_rels
    for r in rels:
        assert field(r, "nullable") is False

    # batches
    batches = list(batches)
    assert len(batches) == 9
    assert [list(row) for row in field(batches[0], "rows")] == [
        ["r1", "extract", "s2", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"],
        ["r2", "extract", "s1", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"],
    ]
    for b in batches[1:]:
        assert list(field(b, "rows")) == []
    for b in batches:
        assert list(field(b, "provenance")) == []