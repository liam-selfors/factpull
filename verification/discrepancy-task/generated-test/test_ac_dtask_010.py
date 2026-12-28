# hotdocs-criterion: sha256:1fdd95d909e7b41b74362c5d87a7cc50ce23b735b91d3a79d350d7ac7404bca2
import json
import os

import duckdb

import discrepancy_task


NOW = "2026-12-28T12:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run_record(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": started_at,
    }


RUNS = [
    run_record("r1", "h10", 1, "2026-12-20T10:00:00Z"),
    run_record("r2", "h10", 2, "2026-12-20T10:00:00Z"),
    run_record("r3", "h12", 1, "2026-12-21T10:00:00Z"),
    run_record("r4", "h12", 2, "2026-12-21T10:00:00Z"),
]

# (observation_id, run_id, claim_id, entity_type, entity_name, attribute, value, quote)
BASE_OBS = [
    ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
    ("p2", "r2", "c2", "project", "alder", "Value", "10000", "worth 10,000"),
    ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
]


def make_workspace(tmp_path):
    w = tmp_path / "ws"
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    with open(ledger / "runs.jsonl", "w", encoding="utf-8") as fh:
        for r in RUNS:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "h10"}), encoding="utf-8")
    return w


def build_db(w, obs_rows, extra=None, discrepancy_tables=False):
    """obs_rows: list of 8-tuples; extra: dict observation_id -> dict of extra columns."""
    path = w / "factpull.duckdb"
    if path.exists():
        os.remove(path)
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at VARCHAR)"
        )
        for r in RUNS:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [r["run_id"], r["kind"], r["source_id"], r["content_hash"], r["model"],
                 r["prompt_version"], r["pass_no"], r["output_digest"], r["started_at"]],
            )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES ('m2', 'bo', '2026-01-07')")

        cols = ["observation_id", "run_id", "claim_id", "claim_key", "kind", "source_id",
                "message_id", "entity_type", "entity_name", "attribute", "value", "quote",
                "location", "confidence"]
        types = ["VARCHAR"] * 13 + ["DOUBLE"]
        if extra is not None:
            cols += ["stated_value", "correction_id"]
            types += ["VARCHAR", "VARCHAR"]
        con.execute(
            "CREATE TABLE main.observation ("
            + ", ".join(c + " " + t for c, t in zip(cols, types)) + ")"
        )
        for (oid, rid, cid, et, en, attr, val, quote) in obs_rows:
            row = [oid, rid, cid, "K", "attribute", "b.eml", "m2", et, en, attr, val, quote, None, 0.9]
            if extra is not None:
                e = extra.get(oid, {})
                if "value" in e:
                    row[10] = e["value"]
                row += [e.get("stated_value"), e.get("correction_id")]
            con.execute(
                "INSERT INTO main.observation VALUES (" + ", ".join(["?"] * len(row)) + ")", row
            )

        if discrepancy_tables:
            con.execute(
                "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
                "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
                "opened_at TIMESTAMPTZ, support INTEGER, runs INTEGER)"
            )
            con.execute(
                "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
            )
            con.execute(
                "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
                "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
                "support INTEGER, runs INTEGER, first_seen VARCHAR, last_seen VARCHAR)"
            )
    finally:
        con.close()


def read_corrections(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


CORRECT_ARGS = ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace"]


def test_correct_one_statement_read_by_two_passes(tmp_path, capsys):
    w = make_workspace(tmp_path)
    build_db(w, BASE_OBS)

    rc = discrepancy_task.main(CORRECT_ARGS + [str(w)], now=NOW)
    out = capsys.readouterr()
    assert rc == 0, out.err

    records = read_corrections(w)
    assert len(records) == 1
    rec = records[0]
    assert rec["action"] == "corrected"
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "worth 10,000",
        "stated_value": "10,000",
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }


def test_correct_split_by_entity_type_is_ambiguous_then_by_id(tmp_path, capsys):
    w = make_workspace(tmp_path)
    obs = [
        ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
        ("p2", "r2", "c2", "contract", "alder", "Value", "10000", "worth 10,000"),
        ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
        ("p3", "r1", "c3", "person", "Alder", "value", "10,000", "worth 10,000"),
    ]
    build_db(w, obs)

    rc = discrepancy_task.main(CORRECT_ARGS + [str(w)], now=NOW)
    out = capsys.readouterr()
    assert rc == 1, out.err
    assert read_corrections(w) == []
    lines = [ln for ln in out.out.splitlines() if ln.strip()]
    assert len(lines) == 3, out.out
    assert lines[0].startswith("p1  ")
    assert lines[1].startswith("p3  ")
    assert lines[2] == "Name one: factpull correct --id p1 ..."

    rc = discrepancy_task.main(
        ["correct", "--id", "p3", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)], now=NOW
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = [r for r in read_corrections(w) if r["action"] == "corrected"]
    assert len(records) == 1
    assert records[0]["target"]["entity_type"] == "person"


def test_discrepancies_lists_uncovered_reading(tmp_path, capsys):
    w = make_workspace(tmp_path)
    build_db(w, BASE_OBS)

    rc = discrepancy_task.main(CORRECT_ARGS + [str(w)], now=NOW)
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_corrections(w)
    assert len(records) == 1
    cid = records[0]["correction_id"]

    obs = list(BASE_OBS) + [
        ("p4", "r2", "c4", "contract", "Alder contract", "contract_value", "10,000", "worth 10,000"),
    ]
    extra = {
        "p1": {"value": "1000", "stated_value": "10,000", "correction_id": cid},
        "p2": {"value": "1000", "stated_value": "10,000", "correction_id": cid},
    }
    build_db(w, obs, extra=extra, discrepancy_tables=True)

    rc = discrepancy_task.main(["discrepancies", "--workspace", str(w)], now=NOW)
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = out.out.rstrip("\n").splitlines()
    expected_head = cid + "/p4  uncovered_reading  open  contract \"Alder contract\" contract_value"
    assert expected_head in lines, out.out
    command = 'factpull correct --id p4 1000 --source-wrong --note "x"'
    assert any("check:" in ln and command in ln for ln in lines), out.out
    assert lines[-1] == "1 discrepancy"