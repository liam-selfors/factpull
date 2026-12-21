# hotdocs-criterion: sha256:9173610c7d4c8e642a5902cf7663744d8c501727eb2c2b651a56db0cc196a664
import json
import os

import duckdb

import eval_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CLAIMS = [
    ("k1", "part", "Box", "size", None, "10"),
    ("k5", "part", "Box", "weight", None, "5"),
    ("k7", "decision", "Case", "colour", None, "red"),
]

DISCREPANCIES = {
    "d1": ("d1", "cross_source", "k1", "10 / 12", "sources/a.txt"),
    "d5": ("d5", "value_conflict", "k5", "5 / 6", "sources/a.txt"),
    "d7": ("d7", "contradiction", "k7", "red / blue", "sources/a.txt"),
}

# Per run number: the decision entity's name and the discrepancy ids flagged.
PLAN = {
    1: ("Paint it blue", ["d1", "d5"]),
    2: ("Paint it blue", ["d1", "d7"]),
    3: ("Paint it green", ["d1"]),
}


def write_db(db_path, k):
    name, flags = PLAN[k]
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.entity (entity_key VARCHAR, entity_type VARCHAR, "
            "name VARCHAR, participant_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.fact (entity_type VARCHAR, entity_name VARCHAR, kind VARCHAR, "
            "attribute VARCHAR, value VARCHAR, source_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.entity_link (from_entity_key VARCHAR, relation VARCHAR, "
            "to_entity_key VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, observed_values VARCHAR, source_ids VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.entity VALUES (?, ?, ?, ?)",
            ["decision-1", "decision", name, "p1"],
        )
        for row in CLAIMS:
            con.execute("INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?)", list(row))
        for d in flags:
            con.execute(
                "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?)",
                list(DISCREPANCIES[d]),
            )
    finally:
        con.close()


def make_build(fail_on_call=None):
    calls = [0]

    def build(workspace):
        calls[0] += 1
        k = int(os.path.basename(workspace).split("-")[1])
        write_db(os.path.join(workspace, "factpull.duckdb"), k)
        if fail_on_call is not None and calls[0] == fail_on_call:
            return 2
        return 0

    return build


def setup_dir(tmp_path, monkeypatch):
    t = tmp_path / "t"
    t.mkdir()
    (t / "a.txt").write_text("Some notes about the box.\n", encoding="utf-8")
    xkey = {
        "about": "test extraction key",
        "expected": [{"id": "e1", "types": ["decision"], "all": [["blue"]]}],
        "noise": [],
    }
    dkey = {
        "about": "test disagreement key",
        "expected": [{"id": "g1", "cases": ["c"], "kinds": ["cross_source"],
                      "all": [["size"]]}],
        "false_alarms": [{"id": "f1", "kinds": ["value_conflict"], "all": [["weight"]]}],
    }
    cases = {
        "cases": [{"id": "c", "sources": ["a.txt"], "extraction_keys": ["xkey.json"],
                   "disagreement_key": "dkey.json"}],
        "not_scored": [{"path": "logs/x.log", "why": "No key."}],
    }
    (t / "xkey.json").write_text(json.dumps(xkey), encoding="utf-8")
    (t / "dkey.json").write_text(json.dumps(dkey), encoding="utf-8")
    (t / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    monkeypatch.chdir(t)
    return t


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert text.endswith("\n")
    return text.split("\n")[:-1]


def test_results_markdown_holds_expected_lines(tmp_path, monkeypatch):
    t = setup_dir(tmp_path, monkeypatch)
    eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out"],
        build=make_build(),
        now=lambda: "2026-12-21T16:00:00Z",
    )
    with open(t / "out" / "results.json", encoding="utf-8") as f:
        results = json.load(f)
    lines = read_lines(t / "out" / "results.md")
    expected = [
        "# Factpull evaluation",
        "Factpull " + str(results["factpull"])
        + ", 3 runs per case, finished 2026-12-21T16:00:00Z.",
        "| c | 1 | 66.7% | 0.0% to 100.0% | 0.0 | n/a |",
        "| c | 1 | 100.0% | 1.7 | 83.3% | 66.7% | 2 of 3 |",
        "| c | value_conflict | 1 | 0 | 1 | 0 |",
        "| c | contradiction | 1 | 0 | 0 | 1 |",
        "| c | cross_source | 3 | 3 | 0 | 0 |",
        "| c | every flag | 3 | 100.0% | 50.0% | 33.3% |",
        "| c | majority | 1 | 100.0% | 100.0% | 100.0% |",
        "- c `d7` contradiction: decision | case | colour | red | red / blue (1 of 3 runs)",
        "- logs/x.log: No key.",
    ]
    pos = -1
    for line in expected:
        assert line in lines[pos + 1:], (line, lines)
        pos = lines.index(line, pos + 1)
    assert not any(line.startswith("Failed runs:") for line in lines)


def test_failed_run_is_recorded(tmp_path, monkeypatch, capsys):
    t = setup_dir(tmp_path, monkeypatch)
    code = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out2"],
        build=make_build(fail_on_call=2),
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "c run 2/3: failed (exit 2)" in out.splitlines()
    with open(t / "out2" / "results.json", encoding="utf-8") as f:
        results = json.load(f)
    case = results["cases"][0]
    assert case["runs"][1] == {"run": 2, "ok": False, "exit_code": 2}
    assert case["summary"]["ok_runs"] == 2
    lines = read_lines(t / "out2" / "results.md")
    i = next(n for n, line in enumerate(lines) if line.startswith("Factpull "))
    assert lines[i + 1] == ""
    assert lines[i + 2] == "Failed runs: c run 2 (exit 2)"
    assert lines[i + 3] == ""


def test_run_without_database_fails(tmp_path, monkeypatch, capsys):
    t = setup_dir(tmp_path, monkeypatch)

    def build(workspace):
        return 0

    code = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out3", "--runs", "1", "--case", "c"],
        build=build,
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "c run 1/1: failed (exit 0)" in out.splitlines()
    lines = read_lines(t / "out3" / "results.md")
    i = lines.index("## Unlabelled flags")
    assert lines[i + 1] == ""
    assert lines[i + 2] == "None."
    assert i + 3 == len(lines) or lines[i + 3] == ""