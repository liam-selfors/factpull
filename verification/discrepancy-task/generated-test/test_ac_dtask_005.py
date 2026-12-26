# hotdocs-criterion: sha256:ae34dff589abeda55e0ce5bda3615f95d5c9acfd6720583eff0a87e9ea26d4df
import json
import os

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TS = "2026-12-20 08:00:00+00"

DISCREPANCY_ROWS = [
    ("d1", "value_conflict", "k1", "open", "metal / plastic", "a.vtt",
     "Values differ: metal / plastic. Check the quoted evidence and resolve to one value.", TS),
    ("d2", "unstable", "k3", "open", "true", "a.vtt", "Seen in 1 of 2 passes.", TS),
    ("d3", "low_support", "k2", "open", "steel", "a.vtt",
     "One weak sighting (confidence 0.6). Confirm \"made of steel\" in a.vtt.", TS),
    ("d4", "unstable", "k1", "open", "plastic", "a.vtt", "Seen in 1 of 2 passes.", TS),
]

CLAIM_ROWS = [
    ("k1", "attribute", "widget", "W1", "material", None, "metal", 2, 2),
    ("k2", "attribute", "widget", "W2", "material", None, "steel", 1, 2),
    ("k3", "entity", "widget", "W3", None, None, "true", 1, 2),
]


def build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "target = " + json.dumps("duckdb") + "\n"
        + "duckdb_path = " + json.dumps("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        for row in DISCREPANCY_ROWS:
            con.execute(
                "INSERT INTO discrepancy VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )
        con.execute(
            "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER)"
        )
        for row in CLAIM_ROWS:
            con.execute("INSERT INTO claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", list(row))
        con.execute(
            "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, "
            "confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        (ledger / name).write_text("", encoding="utf-8")
    return w, ledger


def audit_events(ledger):
    text = (ledger / "audit.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_ac_dtask_005(tmp_path, capsys):
    w, ledger = build_workspace(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    rr = str(repo_root)
    ws = str(w)

    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d2", "--value", "x", "--workspace", ws],
        repo_root=rr, now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it\n"
    )
    assert (ledger / "audit.jsonl").read_text(encoding="utf-8") == ""

    rc = discrepancy_task.main(
        ["resolve", "d4", "--value", "x", "--workspace", ws],
        repo_root=rr, now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it, "
        "or set the value on d1 (value_conflict)\n"
    )

    rc = discrepancy_task.main(
        ["resolve", "d3", "--value", "rubber", "--workspace", ws],
        repo_root=rr, now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = audit_events(ledger)
    assert len(events) == 1
    assert field(events[0], "discrepancy_id") == "d3"
    assert field(events[0], "action") == "resolved"
    assert field(events[0], "value") == "rubber"

    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--workspace", ws],
        repo_root=rr, now="2026-12-20T13:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0
    events = audit_events(ledger)
    assert len(events) >= 1
    assert field(events[-1], "discrepancy_id") == "d2"
    assert field(events[-1], "action") == "accepted"