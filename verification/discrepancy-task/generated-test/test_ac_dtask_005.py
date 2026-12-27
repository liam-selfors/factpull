# hotdocs-criterion: sha256:fae70bdaf7ee3663ae07d0a8c072d7a63095b32b59df034c0aa882dbfdcf0f55
import json
from pathlib import Path

import duckdb

import discrepancy_task


NOW = "2026-12-20T12:00:00Z"
LATER = "2026-12-20T13:00:00Z"

VALUE_D2_ERR = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it\n"
)
VALUE_D4_ERR = (
    "factpull: --value has no effect on this unstable discrepancy; "
    "use --accept to confirm it or --reopen to reopen it, "
    "or set the value on d1 (value_conflict)\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_workspace(root):
    w = root / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        (ledger / name).write_text("", encoding="utf-8")

    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
            "current_value VARCHAR, support INTEGER, runs INTEGER)"
        )
        con.execute(
            "INSERT INTO claim VALUES "
            "('k1', 'attribute', 'product', 'widget', 'material', NULL, 'plastic', 1, 2), "
            "('k2', 'entity', 'product', 'gadget', NULL, NULL, 'true', 1, 2), "
            "('k3', 'attribute', 'product', 'gizmo', 'material', NULL, 'plastic', 2, 2)"
        )
        con.execute(
            "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR, observed_values VARCHAR, "
            "source_ids VARCHAR, suggested_check VARCHAR, opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt', "
            "'Values differ: plastic / rubber. Check the quoted evidence and resolve to one value.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', "
            "'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d3', 'value_conflict', 'k3', 'open', 'plastic / rubber', 'a.vtt', "
            "'Values differ: plastic / rubber. Check the quoted evidence and resolve to one value.', "
            "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
            "('d4', 'unstable', 'k1', 'open', 'plastic', 'a.vtt', "
            "'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 08:00:00+00')"
        )
        con.execute(
            "CREATE TABLE observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, location VARCHAR, "
            "quote VARCHAR, confidence DOUBLE)"
        )
        con.execute(
            "CREATE TABLE discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()
    return w


def audit_events(w):
    path = Path(w) / ".factpull" / "ledger" / "audit.jsonl"
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_value_refused_where_no_build_applies_it(tmp_path, capsys):
    w = str(build_workspace(tmp_path))

    rc = discrepancy_task.main(["resolve", "d2", "--value", "x", "--workspace", w], now=NOW)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == VALUE_D2_ERR
    assert audit_events(w) == []
    assert (Path(w) / ".factpull" / "ledger" / "audit.jsonl").read_text(encoding="utf-8") == ""

    rc = discrepancy_task.main(["resolve", "d4", "--value", "x", "--workspace", w], now=NOW)
    out, err = capsys.readouterr()
    assert rc == 3
    assert err == VALUE_D4_ERR
    assert out == ""
    assert audit_events(w) == []

    rc = discrepancy_task.main(["resolve", "d3", "--value", "rubber", "--workspace", w], now=NOW)
    out, err = capsys.readouterr()
    assert rc == 0
    assert out == "Recorded resolved for d3. The next build applies it.\n"
    events = audit_events(w)
    assert len(events) == 1
    assert field(events[0], "discrepancy_id") == "d3"
    assert field(events[0], "action") == "resolved"
    assert field(events[0], "value") == "rubber"

    rc = discrepancy_task.main(["resolve", "d2", "--accept", "--workspace", w], now=LATER)
    out, err = capsys.readouterr()
    assert rc == 0
    events = audit_events(w)
    assert len(events) >= 2
    assert field(events[-1], "discrepancy_id") == "d2"
    assert field(events[-1], "action") == "accepted"