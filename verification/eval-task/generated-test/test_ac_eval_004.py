# hotdocs-criterion: sha256:8370d67db3dbb8980ad3b8d7aca54223e62461fdca5b581b8cfaf0b263e3d2df
import importlib.util
import json
import os
import sys
from pathlib import Path

import duckdb

import eval_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fp_config():
    gen = next(p for p in Path(eval_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_config")


def _make_db(path, k):
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.entity (entity_key BIGINT, entity_type VARCHAR, "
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
            "CREATE TABLE main.claim (claim_key VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR)"
        )
        if k in (1, 2):
            con.execute(
                "INSERT INTO main.entity VALUES (?, ?, ?, ?)",
                [1, "decision", "Plastic case", None],
            )
            con.execute(
                "INSERT INTO main.fact VALUES (?, ?, ?, ?, ?, ?)",
                ["decision", "Plastic case", "entity", None, None, "sources/a.vtt"],
            )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?)",
            ["k1", "decision", "Case", "material", None, "plastic"],
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?)",
            ["k7", "decision", "Case", "colour", None, "red"],
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?)",
            ["d1", "cross_source", "k1", "rubber / plastic", "sources/a.vtt, sources/spec.csv"],
        )
        if k == 1:
            con.execute(
                "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?)",
                ["d3", "value_conflict", "k1", "battery / battery only", "sources/a.vtt"],
            )
        if k == 3:
            con.execute(
                "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?)",
                ["d7", "contradiction", "k7", "red / blue", "sources/a.vtt"],
            )
    finally:
        con.close()


def _make_build(fp_config, records):
    state = {"calls": 0}

    def build(workspace):
        state["calls"] += 1
        k = state["calls"]
        files = {}
        for root, _dirs, names in os.walk(workspace):
            for name in names:
                full = os.path.join(root, name)
                rel = os.path.relpath(full, workspace).replace(os.sep, "/")
                with open(full, "r", encoding="utf-8", newline="") as fh:
                    files[rel] = fh.read()
        toml_path = os.path.join(workspace, "factpull.toml")
        toml_text = None
        if os.path.isfile(toml_path):
            with open(toml_path, "r", encoding="utf-8", newline="") as fh:
                toml_text = fh.read()
        records.append({"workspace": workspace, "toml": toml_text, "files": files})
        config = fp_config.load_config(workspace)
        db_path = field(field(config, "output"), "duckdb_path")
        _make_db(db_path, k)
        return 0

    return build


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def test_ac_eval_004(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    t = Path(os.getcwd())

    _write(t / "a.vtt", "A")
    _write(t / "spec.csv", "S")
    _write(t / "cache" / "x.json", "{}")
    _write(
        t / "ek.json",
        json.dumps(
            {
                "expected": [
                    {"id": "e1", "source": "sources/a.vtt", "types": ["decision"], "all": [["plastic"]]}
                ],
                "noise": [],
            }
        ),
    )
    _write(
        t / "dk.json",
        json.dumps(
            {
                "expected": [
                    {"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]]}
                ],
                "false_alarms": [
                    {"id": "f1", "kinds": ["value_conflict"], "all": [["battery only"]]}
                ],
            }
        ),
    )
    _write(
        t / "cases.json",
        json.dumps(
            {
                "cases": [
                    {
                        "id": "c",
                        "sources": ["a.vtt", "spec.csv"],
                        "extraction_keys": ["ek.json"],
                        "disagreement_key": "dk.json",
                    }
                ],
                "not_scored": [{"path": "logs/x.log", "why": "No key."}],
            }
        ),
    )

    fp_config = _fp_config()
    default_text = fp_config.default_config_text()

    records = []
    build = _make_build(fp_config, records)

    code = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out", "--cache", "cache"],
        build=build,
        now=lambda: "2026-12-21T16:00:00Z",
    )
    captured = capsys.readouterr()

    assert code == 0
    expected_out = ""
    for k in (1, 2, 3):
        expected_out += "c run " + str(k) + "/3: building\n"
        expected_out += "c run " + str(k) + "/3: ok\n"
    expected_out += "Wrote out/results.json and out/results.md\n"
    assert captured.out == expected_out

    assert [r["workspace"] for r in records] == [
        os.path.join(str(t), "out", "work", "c", "run-1"),
        os.path.join(str(t), "out", "work", "c", "run-2"),
        os.path.join(str(t), "out", "work", "c", "run-3"),
    ]
    for r in records:
        assert os.path.isabs(r["workspace"])
        assert r["toml"] == default_text
        files = r["files"]
        assert files.get("factpull.toml") == default_text
        assert files.get("sources/a.vtt") == "A"
        assert files.get("sources/spec.csv") == "S"
        assert files.get(".factpull/llm/x.json") == "{}"

    with open(t / "out" / "results.json", "r", encoding="utf-8") as fh:
        results = json.loads(fh.read())

    assert list(results.keys()) == [
        "factpull",
        "started_at",
        "finished_at",
        "runs_per_case",
        "cases",
        "not_scored",
    ]
    assert results["runs_per_case"] == 3
    assert results["not_scored"] == [{"path": "logs/x.log", "why": "No key."}]

    case = results["cases"][0]
    assert case["id"] == "c"
    assert case["sources"] == ["sources/a.vtt", "sources/spec.csv"]
    assert len(case["runs"]) == 3
    for run in case["runs"]:
        assert run["ok"] is True

    summary = case["summary"]
    assert summary["extraction"]["recall"] == {
        "mean": 0.6667,
        "min": 0.0,
        "max": 1.0,
        "stdev": 0.4714,
    }
    assert summary["extraction"]["found_in_runs"] == {"e1": 2}
    assert summary["disagreements"]["precision"] == {
        "mean": 0.8333,
        "min": 0.5,
        "max": 1.0,
        "stdev": 0.2357,
    }
    assert summary["stability"] == {
        "flags_seen": 3,
        "in_every_run": 1,
        "changed": 2,
        "changed_share": 0.6667,
    }
    assert summary["baselines"]["every_flag"] == {
        "flags": 3,
        "real": 1,
        "noise": 1,
        "unlabelled": 1,
        "precision": 0.5,
        "precision_floor": 0.3333,
        "recall": 1.0,
    }
    assert summary["baselines"]["majority"] == {
        "flags": 1,
        "real": 1,
        "noise": 0,
        "unlabelled": 0,
        "precision": 1.0,
        "precision_floor": 1.0,
        "recall": 1.0,
    }
    assert summary["unlabelled"] == [
        {
            "discrepancy_id": "d7",
            "kind": "contradiction",
            "text": "decision | case | colour | red | red / blue",
            "runs": 1,
        }
    ]

    # Second invocation with a fresh build callable, counted from 1 again.
    records2 = []
    build2 = _make_build(fp_config, records2)
    code2 = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "two", "--runs", "2"],
        build=build2,
        now=lambda: "2026-12-21T16:00:00Z",
    )
    capsys.readouterr()
    assert code2 == 0
    with open(t / "two" / "results.json", "r", encoding="utf-8") as fh:
        results2 = json.loads(fh.read())
    assert results2["cases"][0]["summary"]["extraction"]["found_in_runs"] == {"e1": 2}