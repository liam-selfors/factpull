# hotdocs-criterion: sha256:fff54e0877976003a7d3a91df499528379a238cb84f4bc024642810c030f1da1
import json
import os

import duckdb
import pytest

import discrepancy_task


EXPECTED_DEFAULT = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)


def ledger_append_events(ledger_dir, events):
    # fact-ledger append(ledger_dir, [], [], events): creates the directory and
    # missing files, then adds each event as one JSON line (sort_keys, ensure_ascii=False).
    os.makedirs(ledger_dir, exist_ok=True)
    for name in ("runs.jsonl", "observations.jsonl", "audit.jsonl"):
        path = os.path.join(ledger_dir, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8"):
                pass
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["k1", "attribute", "decision", "Case", "material", None, "plastic", 2, 2],
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["k2", "entity", "risk", "Yellow", None, None, "true", 1, 2],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d1', 'value_conflict', 'k1', 'open', "
            "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 09:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', "
            "'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9), "
            "('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8), "
            "('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy_observation VALUES "
            "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
        )
    finally:
        con.close()
    assert not (w / ".factpull" / "ledger").exists()
    return w


def run(argv, capsys):
    capsys.readouterr()
    code = discrepancy_task.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def block_heads(out):
    lines = out.splitlines()
    return [line for line in lines[:-1] if not line.startswith(" ")]


def test_default_listing_text(workspace, capsys):
    code, out, err = run(["discrepancies", "--workspace", str(workspace)], capsys)
    assert code == 0
    assert err == ""
    assert out == EXPECTED_DEFAULT


def test_kind_filter(workspace, capsys):
    code, out, err = run(
        ["discrepancies", "--kind", "value_conflict", "--workspace", str(workspace)], capsys
    )
    assert code == 0
    lines = out.splitlines()
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"


def test_status_from_ledger_event(workspace, capsys):
    ledger_dir = str(workspace / ".factpull" / "ledger")
    ledger_append_events(
        ledger_dir,
        [
            {
                "event_id": "e1",
                "at": "2026-12-20T11:00:00Z",
                "discrepancy_id": "d1",
                "action": "resolved",
                "actor": discrepancy_task.default_actor(),
                "note": None,
                "value": "plastic",
                "fingerprint": "plastic|rubber",
            }
        ],
    )

    code, out, err = run(["discrepancies", "--all", "--workspace", str(workspace)], capsys)
    assert code == 0
    heads = block_heads(out)
    assert len(heads) == 3
    assert heads[0].startswith("d2  unstable  open")
    assert heads[1].startswith("d1  value_conflict  resolved")
    assert heads[2].startswith("d3  superseded  accepted")
    assert out.splitlines()[-1] == "3 discrepancies (all statuses)"

    code, out, err = run(["discrepancies", "--workspace", str(workspace)], capsys)
    assert code == 0
    heads = block_heads(out)
    assert len(heads) == 1
    assert heads[0].startswith("d2  unstable  open")
    assert out.splitlines()[-1] == "1 discrepancy"