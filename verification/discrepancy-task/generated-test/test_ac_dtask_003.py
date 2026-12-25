# hotdocs-criterion: sha256:0e0f1901e859114addd24d399c62df5ff7578a25d3e84b68f57a2d4859172e04
import json
import os

import duckdb

import discrepancy_task


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    db_path = w / "facts.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps(str(db_path)) + "\n",
        encoding="utf-8",
    )
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES "
            "('k1', 'attribute', 'decision', 'Case', 'material', NULL, 'plastic', 2, 2), "
            "('k2', 'entity', 'risk', 'Yellow', NULL, NULL, 'true', 1, 2)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', "
            "TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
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

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        opened_at = con.execute(
            "SELECT opened_at FROM main.discrepancy WHERE discrepancy_id = 'd1'"
        ).fetchone()[0]
    finally:
        con.close()
    return str(w), opened_at


def test_ac_dtask_003_json_listing_with_kind_filter(tmp_path, capsys):
    w, opened_at = _build_workspace(tmp_path)
    assert not os.path.exists(os.path.join(w, ".factpull", "ledger"))

    rc = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "value_conflict", "--workspace", w]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err

    items = [
        {
            "discrepancy_id": "d1",
            "kind": "value_conflict",
            "status": "open",
            "claim_key": "k1",
            "entity_type": "decision",
            "entity_name": "Case",
            "subject": "material",
            "target_name": None,
            "current_value": "plastic",
            "values": ["plastic", "rubber"],
            "source_ids": ["a.vtt", "b.docx"],
            "suggested_check": "Values differ.",
            "opened_at": opened_at.isoformat(),
            "support": 2,
            "runs": 2,
            "evidence": [
                {
                    "observation_id": "o1",
                    "source_id": "a.vtt",
                    "message_id": "a.vtt#3",
                    "location": "chars 0-7",
                    "quote": "Plastic.",
                    "confidence": 0.9,
                },
                {
                    "observation_id": "o2",
                    "source_id": "b.docx",
                    "message_id": None,
                    "location": "chars 5-11",
                    "quote": "rubber",
                    "confidence": 0.8,
                },
            ],
        }
    ]
    expected = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
    assert captured.out == expected

    parsed = json.loads(captured.out, object_pairs_hook=lambda pairs: pairs)
    item_pairs = parsed[0]
    assert [k for k, _ in item_pairs] == list(items[0].keys())
    evidence = dict(item_pairs)["evidence"]
    for ev_pairs, ev_expected in zip(evidence, items[0]["evidence"]):
        assert [k for k, _ in ev_pairs] == list(ev_expected.keys())

    rc2 = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "dropped", "--workspace", w]
    )
    captured2 = capsys.readouterr()
    assert rc2 == 0, captured2.err
    assert captured2.out == "[]\n"