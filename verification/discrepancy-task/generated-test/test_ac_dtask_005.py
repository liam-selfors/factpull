# hotdocs-criterion: sha256:01b59af52c651449f3535e478b1f67245920d184dde7351c42bfe21e010154bb
import json
import os

import pytest

import discrepancy_task

duckdb = pytest.importorskip("duckdb")


NOW1 = "2026-12-20T12:00:00Z"
NOW2 = "2026-12-20T13:00:00Z"

UNSTABLE_MSG = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it\n"
)
UNSTABLE_MSG_D1 = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it, "
    "or set the value on d1 (value_conflict)\n"
)


def _build_workspace(root):
    w = os.path.join(str(root), "ws")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write("")

    ledger_dir = os.path.join(w, ".factpull", "ledger")
    os.makedirs(ledger_dir)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        with open(os.path.join(ledger_dir, name), "w", encoding="utf-8") as f:
            f.write("")

    db_path = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
            "current_value VARCHAR)"
        )
        con.execute(
            "INSERT INTO claim VALUES "
            "('k1', 'attribute', 'widget', 'Gizmo', 'material', NULL, 'plastic'), "
            "('k2', 'attribute', 'widget', 'Sprocket', 'color', NULL, 'red'), "
            "('k3', 'attribute', 'widget', 'Gadget', 'material', NULL, 'rubber')"
        )
        con.execute(
            "CREATE TABLE discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, "
            "suggested_check VARCHAR, opened_at TIMESTAMPTZ, "
            "support INTEGER, runs INTEGER)"
        )
        con.execute(
            "INSERT INTO discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / metal', 'a.vtt', "
            "'Sources disagree.', TIMESTAMPTZ '2026-12-20 08:00:00+00', 2, 2), "
            "('d2', 'unstable', 'k2', 'open', 'red', 'a.vtt', "
            "'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 08:00:00+00', 1, 2), "
            "('d3', 'low_support', 'k3', 'open', 'rubber', 'a.vtt', "
            "'Only one weak mention.', TIMESTAMPTZ '2026-12-20 08:00:00+00', 1, 2), "
            "('d4', 'unstable', 'k1', 'open', 'plastic', 'a.vtt', "
            "'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 08:00:00+00', 1, 2)"
        )
        con.execute(
            "CREATE TABLE observation ("
            "observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE discrepancy_observation ("
            "discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()
    return w, os.path.join(ledger_dir, "audit.jsonl")


def _read_events(audit_path):
    with open(audit_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f.read().splitlines() if line.strip()]


def test_resolve_value_refused_where_no_effect_accept_works(tmp_path, capsys):
    w, audit = _build_workspace(tmp_path)

    # --value on an unstable discrepancy with no value row to point to
    rc = discrepancy_task.main(
        ["resolve", "d2", "--value", "x", "--workspace", w], now=NOW1
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == UNSTABLE_MSG
    with open(audit, encoding="utf-8") as f:
        assert f.read() == ""

    # --value on an unstable discrepancy whose claim has a value_conflict row
    rc = discrepancy_task.main(
        ["resolve", "d4", "--value", "x", "--workspace", w], now=NOW1
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == UNSTABLE_MSG_D1
    assert out == ""
    with open(audit, encoding="utf-8") as f:
        assert f.read() == ""

    # --value on a value kind is recorded
    rc = discrepancy_task.main(
        ["resolve", "d3", "--value", "rubber", "--workspace", w], now=NOW1
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = _read_events(audit)
    assert len(events) == 1
    assert events[0]["discrepancy_id"] == "d3"
    assert events[0]["action"] == "resolved"
    assert events[0]["value"] == "rubber"

    # --accept works on the unstable kind
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--workspace", w], now=NOW2
    )
    out, err = capsys.readouterr()
    assert rc == 0
    events = _read_events(audit)
    assert len(events) == 2
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "accepted"