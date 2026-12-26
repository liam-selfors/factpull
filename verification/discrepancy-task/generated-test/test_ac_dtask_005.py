# hotdocs-criterion: sha256:d972e54b39cffe34392a8700b17643fd3438701e9cdcd18f71412325c8fddf72
import json
import os
from pathlib import Path

import pytest

import discrepancy_task

duckdb = pytest.importorskip("duckdb")


def _repo_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _build_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER)"
        )
        con.execute(
            "INSERT INTO claim VALUES "
            "('k1', 'attribute', 'widget', 'Gizmo', 'material', NULL, 'plastic', 1, 2), "
            "('k2', 'entity', 'widget', 'Sprocket', NULL, NULL, 'true', 1, 2), "
            "('k3', 'attribute', 'widget', 'Doohickey', 'grip', NULL, 'steel', 2, 2)"
        )
        con.execute(
            "CREATE TABLE discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt', "
            "'Values differ: plastic / rubber. Check the quoted evidence and resolve to one value.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d3', 'value_conflict', 'k3', 'open', 'rubber / steel', 'a.vtt', "
            "'Values differ: rubber / steel. Check the quoted evidence and resolve to one value.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d4', 'unstable', 'k1', 'open', 'plastic', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00')"
        )
        con.execute(
            "CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DOUBLE)"
        )
    finally:
        con.close()

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        (ledger / name).write_text("", encoding="utf-8")
    return str(w), ledger / "audit.jsonl"


def _events(audit_path):
    text = audit_path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_resolve_value_refused_where_no_effect_accept_works(tmp_path, capsys):
    w, audit = _build_workspace(tmp_path)
    repo_root = _repo_root()

    rc = discrepancy_task.main(
        ["resolve", "d2", "--value", "x", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it\n"
    )
    assert audit.read_text(encoding="utf-8") == ""

    rc = discrepancy_task.main(
        ["resolve", "d4", "--value", "x", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it, "
        "or set the value on d1 (value_conflict)\n"
    )
    assert audit.read_text(encoding="utf-8") == ""

    rc = discrepancy_task.main(
        ["resolve", "d3", "--value", "rubber", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = _events(audit)
    assert len(events) == 1
    assert events[0]["discrepancy_id"] == "d3"
    assert events[0]["action"] == "resolved"
    assert events[0]["value"] == "rubber"

    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T13:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    events = _events(audit)
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "accepted"