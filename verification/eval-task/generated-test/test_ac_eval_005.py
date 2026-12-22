# hotdocs-criterion: sha256:dbb10ba49d1d74361d837564750684f776943fb23e5567d861875c256f319f7e
import json
import os

import pytest

import eval_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# Per-run discrepancy rows: (discrepancy_id, kind, claim_key, observed_values, source_ids)
DISCREPANCIES = {
    1: [("d1", "cross_source", "k1", "red / green", "sources/a.txt")],
    2: [
        ("d1", "cross_source", "k1", "red / green", "sources/a.txt"),
        ("d5", "value_conflict", "k2", "big / small", "sources/a.txt"),
    ],
    3: [
        ("d1", "cross_source", "k1", "red / green", "sources/a.txt"),
        ("d7", "contradiction", "k3", "red / blue", "sources/a.txt"),
    ],
}

# Per-run entity names: the expected item ("colour") is found in runs 1 and 2 only.
ENTITY_NAMES = {1: "colour choice", 2: "colour choice", 3: "budget"}

CLAIMS = [
    ("k1", "decision", "case", "colour", None, "red"),
    ("k2", "decision", "case", "size", None, "big"),
    ("k3", "decision", "case", "colour", None, "red"),
]


def write_db(db_path, run):
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE entity (entity_key VARCHAR, entity_type VARCHAR, "
            "name VARCHAR, participant_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO entity VALUES (?, ?, ?, ?)",
            ["e1", "decision", ENTITY_NAMES[run], None],
        )
        con.execute(
            "CREATE TABLE fact (entity_type VARCHAR, entity_name VARCHAR, kind VARCHAR, "
            "attribute VARCHAR, value VARCHAR, source_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE entity_link (from_entity_key VARCHAR, relation VARCHAR, "
            "to_entity_key VARCHAR)"
        )
        con.execute(
            "CREATE TABLE claim (claim_key VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR)"
        )
        for row in CLAIMS:
            con.execute("INSERT INTO claim VALUES (?, ?, ?, ?, ?, ?)", list(row))
        con.execute(
            "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, observed_values VARCHAR, source_ids VARCHAR)"
        )
        for row in DISCREPANCIES[run]:
            con.execute("INSERT INTO discrepancy VALUES (?, ?, ?, ?, ?)", list(row))
    finally:
        con.close()


def make_build(fail_call=None, fail_code=2):
    calls = {"n": 0}

    def build(workspace):
        calls["n"] += 1
        run = int(os.path.basename(workspace).split("-")[1])
        write_db(os.path.join(workspace, "factpull.duckdb"), run)
        if fail_call is not None and calls["n"] == fail_call:
            return fail_code
        return 0

    return build


def build_no_db(workspace):
    return 0


@pytest.fixture
def t(tmp_path, monkeypatch):
    d = tmp_path / "t"
    d.mkdir()
    (d / "a.txt").write_text("Colour: red.\n", encoding="utf-8")
    key = {
        "about": "extraction key",
        "expected": [{"id": "e1", "types": ["decision"], "all": [["colour"]]}],
        "noise": [],
    }
    (d / "key.json").write_text(json.dumps(key), encoding="utf-8")
    dkey = {
        "about": "disagreement key",
        "expected": [
            {"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["colour"]]}
        ],
        "false_alarms": [{"id": "fa1", "kinds": ["value_conflict"], "all": [["size"]]}],
    }
    (d / "dkey.json").write_text(json.dumps(dkey), encoding="utf-8")
    cases = {
        "cases": [
            {
                "id": "c",
                "sources": ["a.txt"],
                "extraction_keys": ["key.json"],
                "disagreement_key": "dkey.json",
            }
        ],
        "not_scored": [{"path": "logs/x.log", "why": "No key."}],
    }
    (d / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    monkeypatch.chdir(d)
    return d


def assert_in_order(lines, wanted):
    pos = 0
    for w in wanted:
        idx = None
        for i in range(pos, len(lines)):
            if lines[i] == w:
                idx = i
                break
        assert idx is not None, "missing or out of order: " + repr(w) + "\n" + "\n".join(lines)
        pos = idx + 1


def test_results_markdown_all_ok(t, capsys):
    eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out"],
        build=make_build(),
        now=lambda: "2026-12-21T16:00:00Z",
    )
    capsys.readouterr()
    results = json.loads((t / "out" / "results.json").read_text(encoding="utf-8"))
    version = field(results, "factpull")
    text = (t / "out" / "results.md").read_text(encoding="utf-8")
    lines = text.split("\n")
    assert_in_order(
        lines,
        [
            "# Factpull evaluation",
            "Factpull " + str(version) + ", 3 runs per case, finished 2026-12-21T16:00:00Z.",
            "| c | 1 | 66.7% | 0.0% to 100.0% | 0.0 | n/a |",
            "| c | 1 | 100.0% | 1.7 | 83.3% | 66.7% | 2 of 3 |",
            "| c | value_conflict | 1 | 0 | 1 | 0 |",
            "| c | contradiction | 1 | 0 | 0 | 1 |",
            "| c | cross_source | 3 | 3 | 0 | 0 |",
            "| c | every flag | 3 | 100.0% | 50.0% | 33.3% |",
            "| c | majority | 1 | 100.0% | 100.0% | 100.0% |",
            "- c `d7` contradiction: decision | case | colour | red | red / blue (1 of 3 runs)",
            "- logs/x.log: No key.",
        ],
    )
    assert not any(line.startswith("Failed runs:") for line in lines)


def test_failed_second_run(t, capsys):
    rc = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out2"],
        build=make_build(fail_call=2, fail_code=2),
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "c run 2/3: failed (exit 2)" in out.splitlines()
    results = json.loads((t / "out2" / "results.json").read_text(encoding="utf-8"))
    case = results["cases"][0]
    assert case["runs"][1] == {"run": 2, "ok": False, "exit_code": 2}
    assert case["summary"]["ok_runs"] == 2
    version = results["factpull"]
    lines = (t / "out2" / "results.md").read_text(encoding="utf-8").split("\n")
    prefix = "Factpull " + str(version) + ", 3 runs per case, finished "
    idx = next(i for i, line in enumerate(lines) if line.startswith(prefix))
    assert lines[idx + 1] == ""
    assert lines[idx + 2] == "Failed runs: c run 2 (exit 2)"
    assert lines[idx + 3] == ""


def test_no_database_run(t, capsys):
    rc = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out3", "--runs", "1", "--case", "c"],
        build=build_no_db,
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "c run 1/1: failed (exit 0)" in out.splitlines()
    lines = (t / "out3" / "results.md").read_text(encoding="utf-8").split("\n")
    i = lines.index("## Unlabelled flags")
    assert lines[i + 1] == ""
    assert lines[i + 2] == "None."
    assert lines[i + 3] == ""