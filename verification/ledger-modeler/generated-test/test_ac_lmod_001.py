# hotdocs-criterion: sha256:c0a247d9b54c11ff8ff80bc53471b8ab2011004810c7661782491b4907a6be97
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED_NAMES = [
    "extraction_run",
    "observation",
    "claim_2",
    "claim_value",
    "discrepancy",
    "discrepancy_observation",
    "audit_event",
    "open_discrepancy",
    "claim_join",
    "claim_veto",
]


def _build(tmp_path):
    run1 = {
        "run_id": "r1",
        "kind": "extract",
        "source_id": "s2",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-09T10:00:00Z",
    }
    run2 = dict(run1)
    run2["run_id"] = "r2"
    run2["source_id"] = "s1"
    ledger = types.SimpleNamespace(runs=[run1, run2], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    return ledger_modeler.model_ledger(
        ledger, detection, reserved=["claim", "audit_event_2"], repo_root=str(repo_root)
    )


def _entity(model, name):
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("no entity type " + repr(name))


def _fields(et):
    return {field(f, "name"): f for f in field(et, "fields")}


def test_ac_lmod_001_model_and_batches(tmp_path):
    model, batches = _build(tmp_path)

    entity_types = list(field(model, "entity_types"))
    assert [field(et, "name") for et in entity_types] == EXPECTED_NAMES
    for et in entity_types:
        assert list(field(et, "source_ids")) == ["s1", "s2"]

    # extraction_run
    run = _entity(model, "extraction_run")
    expected_run_fields = [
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
    run_fields = list(field(run, "fields"))
    assert [(field(f, "name"), field(f, "type")) for f in run_fields] == expected_run_fields
    for f in run_fields:
        assert field(f, "nullable") is False
    assert list(field(run, "primary_key")) == ["run_id"]

    # keys
    assert list(field(_entity(model, "claim_value"), "primary_key")) == ["claim_key", "value"]
    assert list(field(_entity(model, "discrepancy_observation"), "primary_key")) == [
        "discrepancy_id",
        "observation_id",
    ]

    # discrepancy
    disc_fields = _fields(_entity(model, "discrepancy"))
    assert list(field(disc_fields["status"], "accepted_values")) == ["open", "accepted", "resolved"]
    assert field(disc_fields["opened_at"], "nullable") is True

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
    assert len(batches) == 10
    assert [list(row) for row in field(batches[0], "rows")] == [
        ["r1", "extract", "s2", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"],
        ["r2", "extract", "s1", "h", "m", "p", "1", "d1", "2026-12-09T10:00:00Z"],
    ]
    for b in batches[1:]:
        assert list(field(b, "rows")) == []
    for b in batches:
        assert list(field(b, "provenance")) == []