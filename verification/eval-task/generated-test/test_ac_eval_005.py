# hotdocs-criterion: sha256:ec5f435830ec7ebe75eb47102c417ef997b6d184fa4a59b9db00910cd32f62dc
import json
import os

import duckdb

import eval_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CLAIMS = [
    ("k1", "decision", "Case", "material", None, "rubber"),
    ("k2", "decision", "Power", "battery", None, "battery only"),
    ("k7", "decision", "Case", "colour", None, "red"),
]

FLAG_D1 = ("d1", "cross_source", "k1", "rubber / plastic", "sources/a.txt")
FLAG_D2 = ("d2", "value_conflict", "k2", "battery only / battery", "sources/a.txt")
FLAG_D7 = ("d7", "contradiction", "k7", "red / blue", "sources/a.txt")

FLAGS_BY_RUN = {
    1: [FLAG_D1, FLAG_D2],
    2: [FLAG_D1, FLAG_D7],
    3: [FLAG_D1],
}

COLOUR_BY_RUN = {1: "red", 2: "red", 3: "blue"}


def write_db(workspace, k):
    path = os.path.join(workspace, "factpull.duckdb")
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE entity (entity_key VARCHAR, entity_type VARCHAR, "
            "name VARCHAR, participant_id VARCHAR)"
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
            "CREATE TABLE discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, observed_values VARCHAR, source_ids VARCHAR)"
        )
        con.execute(
            "CREATE TABLE claim (claim_key VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
            "current_value VARCHAR)"
        )
        con.execute(
            "INSERT INTO entity VALUES (?, ?, ?, ?)",
            ["case", "decision", "Case", None],
        )
        con.execute(
            "INSERT INTO fact VALUES (?, ?, ?, ?, ?, ?)",
            ["decision", "Case", "attribute", "colour", COLOUR_BY_RUN[k], "sources/a.txt"],
        )
        for row in CLAIMS:
            con.execute("INSERT INTO claim VALUES (?, ?, ?, ?, ?, ?)", list(row))
        for row in FLAGS_BY_RUN[k]:
            con.execute("INSERT INTO discrepancy VALUES (?, ?, ?, ?, ?)", list(row))
    finally:
        con.close()


def run_number(workspace):
    base = os.path.basename(os.path.normpath(workspace))
    assert base.startswith("run-")
    return int(base[len("run-"):])


def make_build(fail_on_call=None):
    calls = {"n": 0}

    def build(workspace):
        calls["n"] += 1
        write_db(workspace, run_number(workspace))
        if fail_on_call is not None and calls["n"] == fail_on_call:
            return 2
        return 0

    return build


def setup(tmp_path, monkeypatch):
    t = tmp_path / "t"
    t.mkdir()
    (t / "a.txt").write_text("Case colour notes\n", encoding="utf-8")
    xkey = {
        "about": "extraction key",
        "expected": [{"id": "colour", "types": ["decision"], "all": [["red"]]}],
        "noise": [],
    }
    dkey = {
        "about": "disagreement key",
        "expected": [
            {"id": "sheet", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]]}
        ],
        "false_alarms": [
            {"id": "wording", "kinds": ["value_conflict"], "all": [["battery"]]}
        ],
    }
    cases = {
        "cases": [
            {
                "id": "c",
                "sources": ["a.txt"],
                "extraction_keys": ["xkey.json"],
                "disagreement_key": "dkey.json",
            }
        ],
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
    return text.split("\n")


def assert_in_order(lines, expected):
    pos = 0
    for want in expected:
        found = None
        for i in range(pos, len(lines)):
            if lines[i] == want:
                found = i
                break
        assert found is not None, "missing or out of order: " + repr(want) + "\n" + "\n".join(lines)
        pos = found + 1


def test_results_markdown_all_ok(tmp_path, monkeypatch, capsys):
    t = setup(tmp_path, monkeypatch)
    rc = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out"],
        build=make_build(),
        now=lambda: "2026-12-21T16:00:00Z",
    )
    capsys.readouterr()
    assert rc == 0
    with open(t / "out" / "results.json", encoding="utf-8") as f:
        results = json.load(f)
    version = results["factpull"]
    lines = read_lines(t / "out" / "results.md")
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


def test_failed_run_reported(tmp_path, monkeypatch, capsys):
    t = setup(tmp_path, monkeypatch)
    rc = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out2"],
        build=make_build(fail_on_call=2),
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "c run 2/3: failed (exit 2)" in out.splitlines()
    with open(t / "out2" / "results.json", encoding="utf-8") as f:
        results = json.load(f)
    case = results["cases"][0]
    assert case["runs"][1] == {"run": 2, "ok": False, "exit_code": 2}
    assert case["summary"]["ok_runs"] == 2
    lines = read_lines(t / "out2" / "results.md")
    idx = next(i for i, line in enumerate(lines) if line.startswith("Factpull "))
    assert lines[idx + 1] == ""
    assert lines[idx + 2] == "Failed runs: c run 2 (exit 2)"


def test_no_database_counts_as_failed(tmp_path, monkeypatch, capsys):
    t = setup(tmp_path, monkeypatch)

    def build(workspace):
        return 0

    rc = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out3", "--runs", "1", "--case", "c"],
        build=build,
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "c run 1/1: failed (exit 0)" in out.splitlines()
    lines = read_lines(t / "out3" / "results.md")
    idx = lines.index("## Unlabelled flags")
    body = []
    for line in lines[idx + 1:]:
        if line.startswith("## "):
            break
        if line != "":
            body.append(line)
    assert body == ["None."]