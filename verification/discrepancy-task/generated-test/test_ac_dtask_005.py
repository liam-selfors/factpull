# hotdocs-criterion: sha256:794cfcab9fdcd8c11cf52cc759e92ed17204080cbf8a2379409db69b82df69f4
"""AC-DTASK-005: resolve --value refuses a discrepancy on which no build would
apply the value; --value works on a value kind and --accept works on every kind.

Covers: R-DTASK-004
"""
import json
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


NOW1 = "2026-12-20T12:00:00Z"
NOW2 = "2026-12-20T13:00:00Z"

MSG_D2 = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it\n"
)
MSG_D4 = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it, "
    "or set the value on d1 (value_conflict)\n"
)


def _repo_root():
    gen = next(
        p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
    )
    return str(gen.parent)


def _audit_events(w):
    path = Path(w) / ".factpull" / "ledger" / "audit.jsonl"
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


@pytest.fixture
def w(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")

    ledger = ws / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        (ledger / name).write_text("", encoding="utf-8")

    db = ws / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute(
            "CREATE TABLE claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER, first_seen VARCHAR, last_seen VARCHAR)"
        )
        claims = [
            # k1: an attribute claim with a value_conflict (d1) and an unstable row (d4)
            ("k1", "attribute", "product", "widget", "material", None, "plastic",
             1, 2, "2026-12-20T08:00:00Z", "2026-12-20T08:00:00Z"),
            # k2: an entity claim: a value has no effect on it
            ("k2", "entity", "product", "gadget", None, None, "true",
             1, 2, "2026-12-20T08:00:00Z", "2026-12-20T08:00:00Z"),
            # k3: an attribute claim with a value_conflict (d3)
            ("k3", "attribute", "product", "gizmo", "material", None, "plastic",
             2, 2, "2026-12-20T08:00:00Z", "2026-12-20T08:00:00Z"),
        ]
        for row in claims:
            con.execute("INSERT INTO claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(row))

        con.execute(
            "CREATE TABLE discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        rows = [
            ("d1", "value_conflict", "k1", "open", "plastic / rubber", "a.vtt",
             "Values differ: plastic / rubber. Check the quoted evidence and resolve to one value."),
            ("d2", "unstable", "k2", "open", "true", "a.vtt", "Seen in 1 of 2 passes."),
            ("d3", "value_conflict", "k3", "open", "plastic / rubber", "a.vtt",
             "Values differ: plastic / rubber. Check the quoted evidence and resolve to one value."),
            ("d4", "unstable", "k1", "open", "plastic", "a.vtt", "Seen in 1 of 2 passes."),
        ]
        for row in rows:
            con.execute(
                "INSERT INTO discrepancy VALUES (?, ?, ?, ?, ?, ?, ?, "
                "TIMESTAMPTZ '2026-12-20 08:00:00+00')",
                list(row),
            )
    finally:
        con.close()
    return str(ws)


def _main(argv, now):
    return discrepancy_task.main(argv, repo_root=_repo_root(), now=now)


def test_value_refused_on_unstable_without_value_kind_sibling(w, capsys):
    rc = _main(["resolve", "d2", "--value", "x", "--workspace", w], NOW1)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == MSG_D2
    assert _audit_events(w) == []


def test_value_refused_on_unstable_names_value_kind_sibling(w, capsys):
    rc = _main(["resolve", "d4", "--value", "x", "--workspace", w], NOW1)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == MSG_D4
    assert _audit_events(w) == []


def test_refusals_then_value_and_accept_are_recorded(w, capsys):
    rc = _main(["resolve", "d2", "--value", "x", "--workspace", w], NOW1)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == MSG_D2
    assert _audit_events(w) == []

    rc = _main(["resolve", "d4", "--value", "x", "--workspace", w], NOW1)
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == MSG_D4
    assert _audit_events(w) == []

    rc = _main(["resolve", "d3", "--value", "rubber", "--workspace", w], NOW1)
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = _audit_events(w)
    assert len(events) == 1
    assert events[0]["discrepancy_id"] == "d3"
    assert events[0]["action"] == "resolved"
    assert events[0]["value"] == "rubber"

    rc = _main(["resolve", "d2", "--accept", "--workspace", w], NOW2)
    out, err = capsys.readouterr()
    assert rc == 0, err
    events = _audit_events(w)
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "accepted"