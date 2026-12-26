# hotdocs-criterion: sha256:633e3d0d40f1626a8b5572e176678fbbf307eefea1e2c31a2fa26fdcf0318ce4
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _location(start, end):
    return {"row": None, "column": None, "pointer": None, "start": start, "end": end, "page": None}


def _fact(kind, entity_type, entity_name, attribute, value, value_type, start, end, quote, confidence):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": _location(start, end),
            "quote": quote,
            "confidence": confidence,
        },
    }


def _build_inputs():
    r1 = {
        "run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h",
        "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1",
        "started_at": "2026-12-09T10:00:00Z",
    }
    r2 = dict(r1)
    r2.update({"run_id": "r2", "pass_no": 2, "output_digest": "d2", "started_at": "2026-12-09T10:00:01Z"})

    o1 = {
        "observation_id": "o1", "run_id": "r1", "claim_key": "a|c",
        "fact": _fact("attribute", "decision", "Case thickness", "value", "2.5 cm", "string",
                      3, 9, "2.5 cm", 0.9),
        "message_id": "m1",
    }
    o2 = {
        "observation_id": "o2", "run_id": "r2", "claim_key": "a|c",
        "fact": _fact("attribute", "decision", "Case thickness", "value", "3 cm", "string",
                      20, 24, "3 cm", 0.8),
        "message_id": None,
    }
    o3 = {
        "observation_id": "o3", "run_id": "r1", "claim_key": "e|y",
        "fact": _fact("entity", "risk", "Yellow", None, None, None, 30, 36, "yellow", 0.6),
        "message_id": "m2",
    }
    event = {
        "event_id": "e1", "at": "2026-12-09T10:00:02Z", "discrepancy_id": "x9", "action": "closed",
        "actor": "rule:detector", "note": "no longer observed", "value": None, "fingerprint": None,
    }
    ledger = types.SimpleNamespace(runs=[r1, r2], observations=[o1, o2, o3], events=[event])

    c1 = types.SimpleNamespace(
        claim_key="a|c", kind="attribute", entity_type="decision", entity_name="Case thickness",
        subject="value", target_name=None, current_value="2.5 cm", support=2, runs=2,
        first_seen="2026-12-09T10:00:00Z", last_seen="2026-12-09T10:00:01Z",
    )
    c2 = types.SimpleNamespace(
        claim_key="e|y", kind="entity", entity_type="risk", entity_name="Yellow",
        subject=None, target_name=None, current_value="true", support=1, runs=2,
        first_seen="2026-12-09T10:00:00Z", last_seen="2026-12-09T10:00:00Z",
    )
    v1 = types.SimpleNamespace(claim_key="a|c", value="2.5 cm", observations=1,
                               first_seen="2026-12-09T10:00:00Z", last_seen="2026-12-09T10:00:00Z")
    v2 = types.SimpleNamespace(claim_key="a|c", value="3 cm", observations=1,
                               first_seen="2026-12-09T10:00:01Z", last_seen="2026-12-09T10:00:01Z")
    dd1 = types.SimpleNamespace(
        discrepancy_id="dd1", kind="value_conflict", claim_key="a|c", status="open",
        values=["2.5 cm", "3 cm"], observation_ids=["o1", "o2"], source_ids=["s"],
        suggested_check="Resolve.", opened_at="2026-12-09T11:00:00Z",
    )
    dd2 = types.SimpleNamespace(
        discrepancy_id="dd2", kind="unstable", claim_key="e|y", status="accepted",
        values=["true"], observation_ids=["o3"], source_ids=["s"],
        suggested_check="Confirm.", opened_at=None,
    )
    detection = types.SimpleNamespace(claims=[c1, c2], values=[v1, v2], discrepancies=[dd1, dd2])
    return ledger, detection


def _batches_by_entity(batches):
    out = {}
    for b in batches:
        out[field(b, "entity")] = b
    return out


def test_ac_lmod_002_rows(tmp_path):
    ledger, detection = _build_inputs()
    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(tmp_path))
    _model, batches = result
    by = _batches_by_entity(batches)

    def rows(name):
        return [list(r) for r in field(by[name], "rows")]

    # observation
    assert rows("observation") == [
        ["o1", "r1", "a|c", "s", "m1", "attribute", "decision", "Case thickness", "value", "2.5 cm",
         None, None, None, "2.5 cm", "chars 3-9", "0.9", None],
        ["o2", "r2", "a|c", "s", None, "attribute", "decision", "Case thickness", "value", "3 cm",
         None, None, None, "3 cm", "chars 20-24", "0.8", None],
        ["o3", "r1", "e|y", "s", "m2", "entity", "risk", "Yellow", None, None,
         None, None, None, "yellow", "chars 30-36", "0.6", None],
    ]

    # claim (compared by column name; claim_id and group_id are None here)
    claim_columns = list(field(by["claim"], "columns"))
    expected_claims = [
        {"claim_key": "a|c", "kind": "attribute", "entity_type": "decision", "entity_name": "Case thickness",
         "subject": "value", "target_name": None, "current_value": "2.5 cm", "support": "2", "runs": "2",
         "first_seen": "2026-12-09T10:00:00Z", "last_seen": "2026-12-09T10:00:01Z",
         "claim_id": None, "group_id": None},
        {"claim_key": "e|y", "kind": "entity", "entity_type": "risk", "entity_name": "Yellow",
         "subject": None, "target_name": None, "current_value": "true", "support": "1", "runs": "2",
         "first_seen": "2026-12-09T10:00:00Z", "last_seen": "2026-12-09T10:00:00Z",
         "claim_id": None, "group_id": None},
    ]
    assert claim_columns[:12] == [
        "claim_key", "kind", "entity_type", "entity_name", "subject", "target_name", "current_value",
        "support", "runs", "first_seen", "last_seen", "claim_id",
    ]
    assert rows("claim") == [[e.get(c) for c in claim_columns] for e in expected_claims]

    # claim_value
    assert rows("claim_value") == [
        ["a|c", "2.5 cm", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"],
        ["a|c", "3 cm", "1", "2026-12-09T10:00:01Z", "2026-12-09T10:00:01Z"],
        ["e|y", "Yellow", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"],
    ]

    # discrepancy
    assert rows("discrepancy") == [
        ["dd1", "value_conflict", "a|c", "open", "2.5 cm / 3 cm", "s", "Resolve.", "2026-12-09T11:00:00Z"],
        ["dd2", "unstable", "e|y", "accepted", "true", "s", "Confirm.", None],
    ]

    # discrepancy_observation
    assert rows("discrepancy_observation") == [["dd1", "o1"], ["dd1", "o2"], ["dd2", "o3"]]

    # audit_event
    assert rows("audit_event") == [
        ["e1", "2026-12-09T10:00:02Z", "x9", "closed", "rule:detector", "no longer observed", None, None],
    ]

    # claim_join
    assert rows("claim_join") == []

    # open_discrepancy
    assert rows("open_discrepancy") == [
        ["dd1", "value_conflict", "decision", "Case thickness", "value", None, "2.5 cm",
         "2.5 cm / 3 cm", "2", "2", "Resolve.",
         "s [message m1]: \"2.5 cm\"\ns [chars 20-24]: \"3 cm\"", "2026-12-09T11:00:00Z"],
    ]