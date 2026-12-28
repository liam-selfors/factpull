# hotdocs-criterion: sha256:7782de3780b8f9e41179d2280b7d38f79e2c1f66d1812a7c72a77d139e17ee5c
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-28T12:00:00Z"

RUNS = [
    ("r1", "h10", 1, "2026-12-20T10:00:00Z"),
    ("r2", "h10", 2, "2026-12-20T10:00:00Z"),
    ("r3", "h12", 1, "2026-12-21T10:00:00Z"),
    ("r4", "h12", 2, "2026-12-21T10:00:00Z"),
]

OBS_COLUMNS = [
    ("observation_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("claim_id", "VARCHAR"),
    ("claim_key", "VARCHAR"),
    ("kind", "VARCHAR"),
    ("entity_type", "VARCHAR"),
    ("entity_name", "VARCHAR"),
    ("attribute", "VARCHAR"),
    ("value", "VARCHAR"),
    ("quote", "VARCHAR"),
    ("source_id", "VARCHAR"),
    ("message_id", "VARCHAR"),
    ("location", "VARCHAR"),
    ("confidence", "DOUBLE"),
    ("stated_value", "VARCHAR"),
    ("correction_id", "VARCHAR"),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def obs(observation_id, run_id, claim_id, entity_type, entity_name, attribute, value, quote,
        stated_value=None, correction_id=None):
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_id": claim_id,
        "claim_key": "K",
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "quote": quote,
        "source_id": "b.eml",
        "message_id": "m2",
        "location": None,
        "confidence": 0.9,
        "stated_value": stated_value,
        "correction_id": correction_id,
    }


FIRST_OBS = [
    obs("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
    obs("p2", "r2", "c2", "project", "alder", "Value", "10000", "worth 10,000"),
    obs("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
]


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / ".factpull" / "ledger").mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    lines = []
    for run_id, content_hash, pass_no, started_at in RUNS:
        rec = {
            "run_id": run_id,
            "kind": "extraction",
            "source_id": "b.eml",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "d-" + run_id,
            "started_at": started_at,
        }
        lines.append(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    (w / ".factpull" / "ledger" / "runs.jsonl").write_text("".join(lines), encoding="utf-8")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "h10"}), encoding="utf-8")
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    return w, str(repo_root)


def build_db(w, observations, with_discrepancy_tables=False):
    path = str(w / "factpull.duckdb")
    if os.path.exists(path):
        os.remove(path)
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at VARCHAR)"
        )
        for run_id, content_hash, pass_no, started_at in RUNS:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [run_id, "extraction", "b.eml", content_hash, "m", "p", pass_no, "d-" + run_id, started_at],
            )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m2", "bo", "2026-01-07"])
        cols = ", ".join(name + " " + typ for name, typ in OBS_COLUMNS)
        con.execute("CREATE TABLE main.observation (" + cols + ")")
        placeholders = ", ".join("?" for _ in OBS_COLUMNS)
        for row in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (" + placeholders + ")",
                [row[name] for name, _ in OBS_COLUMNS],
            )
        if with_discrepancy_tables:
            con.execute(
                "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
                "status VARCHAR, observed_values VARCHAR, observation_ids VARCHAR, source_ids VARCHAR, "
                "suggested_check VARCHAR, opened_at TIMESTAMP WITH TIME ZONE)"
            )
            con.execute(
                "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
            )
            con.execute(
                "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
                "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
                "support INTEGER, runs INTEGER, first_seen VARCHAR, last_seen VARCHAR, entered INTEGER)"
            )
    finally:
        con.close()


def read_corrections(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def correct_alder(w, repo_root):
    return discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        repo_root=repo_root,
        now=NOW,
    )


def test_one_statement_read_by_two_passes_is_the_target(tmp_path, capsys):
    w, repo_root = make_workspace(tmp_path)
    build_db(w, FIRST_OBS)

    rc = correct_alder(w, repo_root)
    capsys.readouterr()

    assert rc == 0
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


def split_obs():
    rows = [dict(r) for r in FIRST_OBS]
    rows[1]["entity_type"] = "contract"
    rows.append(obs("p3", "r1", "c3", "person", "Alder", "value", "10,000", "worth 10,000"))
    return rows


def test_two_things_in_one_sentence_are_two_statements(tmp_path, capsys):
    w, repo_root = make_workspace(tmp_path)
    build_db(w, split_obs())

    rc = correct_alder(w, repo_root)
    out = capsys.readouterr().out

    assert rc == 1
    assert read_corrections(w) == []
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 3, out
    assert lines[0].startswith("p1  "), out
    assert lines[1].startswith("p3  "), out
    for line in lines[:2]:
        assert "b.eml" in line
        assert "bo" in line
        assert '"worth 10,000"' in line
    assert lines[2].startswith("Name one: factpull correct --id p1 "), out


def test_id_names_the_person_statement(tmp_path, capsys):
    w, repo_root = make_workspace(tmp_path)
    build_db(w, split_obs())

    rc = discrepancy_task.main(
        ["correct", "--id", "p3", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        repo_root=repo_root,
        now=NOW,
    )
    capsys.readouterr()

    assert rc == 0
    records = read_corrections(w)
    assert len(records) == 1
    assert records[0]["target"]["entity_type"] == "person"


def test_uncovered_reading_is_listed(tmp_path, capsys):
    w, repo_root = make_workspace(tmp_path)
    build_db(w, FIRST_OBS)
    assert correct_alder(w, repo_root) == 0
    capsys.readouterr()
    records = read_corrections(w)
    assert len(records) == 1
    cid = records[0]["correction_id"]

    rows = [dict(r) for r in FIRST_OBS]
    for row in rows[:2]:
        row["value"] = "1000"
        row["stated_value"] = "10,000"
        row["correction_id"] = cid
    rows.append(obs("p4", "r2", "c4", "contract", "Alder contract", "contract_value", "10,000", "worth 10,000"))
    build_db(w, rows, with_discrepancy_tables=True)

    rc = discrepancy_task.main(["discrepancies", "--workspace", str(w)], repo_root=repo_root, now=NOW)
    out = capsys.readouterr().out

    assert rc == 0
    lines = out.splitlines()
    expected_first = cid + '/p4  uncovered_reading  open  contract "Alder contract" contract_value'
    assert expected_first in lines, out
    check_lines = [line for line in lines if line.strip().startswith("check:")]
    assert any('factpull correct --id p4 1000 --source-wrong --note "x"' in line for line in check_lines), out
    assert out.rstrip("\n").endswith("1 discrepancy"), out