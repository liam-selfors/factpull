# hotdocs-criterion: sha256:651482920901b9965b30c6444b304f687e38c75493b95e918c61bcde1543f801
import json
import os

import duckdb

import discrepancy_task


UNSTABLE_D2_ERR = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it\n"
)
UNSTABLE_D4_ERR = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it, "
    "or set the value on d1 (value_conflict)\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workspace(root):
    w = os.path.join(str(root), "w")
    os.makedirs(w)
    with open(os.path.join(w, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(
            "[model]\n"
            "provider = \"none\"\n"
            "\n"
            "[output]\n"
            "target = \"duckdb\"\n"
            "duckdb_path = \"factpull.duckdb\"\n"
        )

    db_path = os.path.join(w, "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        rows = [
            ("d1", "value_conflict", "k1", "open", "plastic / rubber", "a.vtt",
             "Values differ: plastic / rubber. Check the quoted evidence and resolve to one value.",
             "2026-12-20 08:00:00+00"),
            ("d2", "unstable", "k2", "open", "red", "a.vtt",
             "Seen in 1 of 2 passes.", "2026-12-20 08:00:00+00"),
            ("d3", "superseded", "k3", "open", "plastic / rubber", "a.vtt",
             "material was given as rubber, after plastic. Confirm the earlier value no longer holds.",
             "2026-12-20 08:00:00+00"),
            ("d4", "unstable", "k1", "open", "plastic", "a.vtt",
             "Seen in 1 of 2 passes.", "2026-12-20 08:00:00+00"),
        ]
        for row in rows:
            con.execute(
                "INSERT INTO discrepancy VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )

        con.execute(
            "CREATE TABLE claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER, first_seen TIMESTAMPTZ, last_seen TIMESTAMPTZ)"
        )
        claims = [
            ("k1", "attribute", "widget", "W1", "material", None, "plastic", 1, 2),
            ("k2", "attribute", "widget", "W2", "color", None, "red", 1, 2),
            ("k3", "attribute", "widget", "W3", "material", None, "rubber", 2, 2),
        ]
        for c in claims:
            con.execute(
                "INSERT INTO claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "CAST('2026-12-20 08:00:00+00' AS TIMESTAMPTZ), "
                "CAST('2026-12-20 08:00:00+00' AS TIMESTAMPTZ))",
                list(c),
            )

        con.execute(
            "CREATE TABLE observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE, "
            "kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR)"
        )
        con.execute(
            "CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()

    ledger = os.path.join(w, ".factpull", "ledger")
    os.makedirs(ledger)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        with open(os.path.join(ledger, name), "w", encoding="utf-8"):
            pass
    return w, os.path.join(ledger, "audit.jsonl")


def _events(audit_path):
    with open(audit_path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def test_ac_dtask_005_value_refused_where_no_build_applies_it(tmp_path, capsys):
    w, audit = _build_workspace(tmp_path)
    capsys.readouterr()

    rc = discrepancy_task.main(
        ["resolve", "d2", "--value", "x", "--workspace", w], now="2026-12-20T12:00:00Z"
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == UNSTABLE_D2_ERR
    with open(audit, encoding="utf-8") as fh:
        assert fh.read() == ""

    rc = discrepancy_task.main(
        ["resolve", "d4", "--value", "x", "--workspace", w], now="2026-12-20T12:00:00Z"
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == UNSTABLE_D4_ERR
    assert out == ""
    assert _events(audit) == []

    rc = discrepancy_task.main(
        ["resolve", "d3", "--value", "rubber", "--workspace", w], now="2026-12-20T12:00:00Z"
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = _events(audit)
    assert len(events) == 1
    assert field(events[0], "discrepancy_id") == "d3"
    assert field(events[0], "action") == "resolved"
    assert field(events[0], "value") == "rubber"

    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--workspace", w], now="2026-12-20T13:00:00Z"
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    events = _events(audit)
    assert len(events) == 2
    assert field(events[-1], "discrepancy_id") == "d2"
    assert field(events[-1], "action") == "accepted"