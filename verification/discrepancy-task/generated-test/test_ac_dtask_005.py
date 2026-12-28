# hotdocs-criterion: sha256:e82920fb8bd9ee6a4acac184f29942184f7b3186cdb7b2e246adcf25f45c9a2c
import json
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _events(ledger):
    text = (ledger / "audit.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
        "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
        "support INTEGER, runs INTEGER)"
    )
    con.execute(
        "INSERT INTO claim VALUES "
        "('k1', 'attribute', 'widget', 'w1', 'material', NULL, 'plastic', 1, 2), "
        "('k2', 'entity', 'widget', 'w2', NULL, NULL, 'true', 1, 2), "
        "('k3', 'attribute', 'widget', 'w3', 'material', NULL, 'plastic', 2, 2)"
    )
    con.execute(
        "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
        "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
        "opened_at TIMESTAMPTZ)"
    )
    con.execute(
        "INSERT INTO discrepancy VALUES "
        "('d1', 'value_conflict', 'k1', 'open', 'plastic / steel', 'a.vtt', "
        "'Values differ: plastic / steel. Check the quoted evidence and resolve to one value.', "
        "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
        "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
        "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
        "('d3', 'value_conflict', 'k3', 'open', 'plastic / rubber', 'a.vtt', "
        "'Values differ: plastic / rubber. Check the quoted evidence and resolve to one value.', "
        "TIMESTAMPTZ '2026-12-20 08:00:00+00'), "
        "('d4', 'unstable', 'k1', 'open', 'plastic', 'a.vtt', 'Seen in 1 of 2 passes.', "
        "TIMESTAMPTZ '2026-12-20 08:00:00+00')"
    )
    con.close()
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        (ledger / name).write_text("", encoding="utf-8")
    return w, ledger


def test_ac_dtask_005(workspace, capsys):
    w, ledger = workspace
    ws = str(w)

    rc = discrepancy_task.main(
        ["resolve", "d2", "--value", "x", "--workspace", ws], now="2026-12-20T12:00:00Z"
    )
    out = capsys.readouterr()
    assert rc == 3
    assert out.out == ""
    assert out.err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it\n"
    )
    assert _events(ledger) == []

    rc = discrepancy_task.main(
        ["resolve", "d4", "--value", "x", "--workspace", ws], now="2026-12-20T12:00:00Z"
    )
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == (
        "factpull: --value has no effect on this unstable discrepancy; "
        "use --accept to confirm it or --reopen to reopen it, "
        "or set the value on d1 (value_conflict)\n"
    )
    assert _events(ledger) == []

    rc = discrepancy_task.main(
        ["resolve", "d3", "--value", "rubber", "--workspace", ws], now="2026-12-20T12:00:00Z"
    )
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == "Recorded resolved for d3. The next build applies it.\n"
    events = _events(ledger)
    assert len(events) == 1
    assert field(events[0], "discrepancy_id") == "d3"
    assert field(events[0], "action") == "resolved"
    assert field(events[0], "value") == "rubber"

    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--workspace", ws], now="2026-12-20T13:00:00Z"
    )
    capsys.readouterr()
    assert rc == 0
    events = _events(ledger)
    assert field(events[-1], "discrepancy_id") == "d2"
    assert field(events[-1], "action") == "accepted"