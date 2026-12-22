# hotdocs-criterion: sha256:a78efc4f5bf29ec8a2606f9ac2a3e978d32d52c5b911f60aaf2ea0f7b4601613
import importlib.util
import json
import os
import statistics
import sys
from pathlib import Path

import duckdb

import eval_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_fp_config():
    gen = next(p for p in Path(eval_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-config"
    path = base / "fp_config.py" if (base / "fp_config.py").is_file() else base / "fp_config" / "__init__.py"
    return load_module(str(path), "fp_config")


def _write_db(path, k):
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
    state = {"k": 0}

    def build(workspace):
        state["k"] += 1
        k = state["k"]
        files = {}
        for dirpath, _dirnames, filenames in os.walk(workspace):
            for name in filenames:
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, workspace).replace(os.sep, "/")
                with open(full, encoding="utf-8") as fh:
                    files[rel] = fh.read()
        toml_path = os.path.join(workspace, "factpull.toml")
        with open(toml_path, encoding="utf-8") as fh:
            toml_text = fh.read()
        records.append({"workspace": workspace, "toml": toml_text, "files": files})
        config = fp_config.load_config(workspace)
        db_path = field(field(config, "output"), "duckdb_path")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        _write_db(db_path, k)
        return 0

    return build


def test_ac_eval_004(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    fp_config = _load_fp_config()

    (tmp_path / "a.vtt").write_text("A", encoding="utf-8")
    (tmp_path / "spec.csv").write_text("S", encoding="utf-8")
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "x.json").write_text("{}", encoding="utf-8")
    ek = {
        "expected": [
            {"id": "e1", "source": "sources/a.vtt", "types": ["decision"], "all": [["plastic"]]}
        ],
        "noise": [],
    }
    dk = {
        "expected": [
            {"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]]}
        ],
        "false_alarms": [
            {"id": "f1", "kinds": ["value_conflict"], "all": [["battery only"]]}
        ],
    }
    cases = {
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
    (tmp_path / "ek.json").write_text(json.dumps(ek), encoding="utf-8")
    (tmp_path / "dk.json").write_text(json.dumps(dk), encoding="utf-8")
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")

    records = []
    build = _make_build(fp_config, records)
    code = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "out", "--cache", "cache"],
        build=build,
        now=lambda: "2026-12-21T16:00:00Z",
    )
    out = capsys.readouterr().out
    assert code == 0
    expected_stdout = ""
    for k in (1, 2, 3):
        expected_stdout += "c run " + str(k) + "/3: building\n"
        expected_stdout += "c run " + str(k) + "/3: ok\n"
    expected_stdout += "Wrote out/results.json and out/results.md\n"
    assert out == expected_stdout

    default_text = fp_config.default_config_text()
    assert len(records) == 3
    for k, rec in enumerate(records, start=1):
        expected_ws = os.path.abspath(os.path.join("out", "work", "c", "run-" + str(k)))
        assert rec["workspace"] == expected_ws
        assert os.path.isabs(rec["workspace"])
        assert rec["toml"] == default_text
        assert rec["files"] == {
            "factpull.toml": default_text,
            "sources/a.vtt": "A",
            "sources/spec.csv": "S",
            ".factpull/llm/x.json": "{}",
        }

    results = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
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
        "mean": 0.6667, "min": 0.0, "max": 1.0, "stdev": 0.4714
    }
    assert summary["extraction"]["found_in_runs"] == {"e1": 2}
    assert summary["disagreements"]["precision"] == {
        "mean": 0.8333, "min": 0.5, "max": 1.0, "stdev": 0.2357
    }
    assert summary["stability"] == {
        "flags_seen": 3, "in_every_run": 1, "changed": 2, "changed_share": 0.6667
    }
    assert summary["baselines"]["every_flag"] == {
        "flags": 3, "real": 1, "noise": 1, "unlabelled": 1,
        "precision": 0.5, "precision_floor": 0.3333, "recall": 1.0,
    }
    assert summary["baselines"]["majority"] == {
        "flags": 1, "real": 1, "noise": 0, "unlabelled": 0,
        "precision": 1.0, "precision_floor": 1.0, "recall": 1.0,
    }
    assert summary["unlabelled"] == [
        {
            "discrepancy_id": "d7",
            "kind": "contradiction",
            "text": "decision | case | colour | red | red / blue",
            "runs": 1,
        }
    ]

    # Second invocation: a fresh build callable, counted from 1 again, two runs.
    records2 = []
    build2 = _make_build(fp_config, records2)
    code2 = eval_task.main(
        ["eval", "--cases", "cases.json", "--out", "two", "--runs", "2"],
        build=build2,
        now=lambda: "2026-12-21T16:00:00Z",
    )
    capsys.readouterr()
    assert code2 == 0
    results2 = json.loads((tmp_path / "two" / "results.json").read_text(encoding="utf-8"))
    assert results2["cases"][0]["summary"]["extraction"]["found_in_runs"] == {"e1": 2}

    # Unrounded summary.
    dk_loaded = json.loads((tmp_path / "dk.json").read_text(encoding="utf-8"))
    raw = eval_task.summarize(case["runs"], dk_loaded, "c", digits=None)
    extraction = field(raw, "extraction")
    recall = field(extraction, "recall")
    assert field(recall, "mean") == statistics.mean([1.0, 1.0, 0.0])
    assert field(recall, "mean") != 0.6667
    stability = field(raw, "stability")
    assert field(stability, "changed_share") == 2 / 3
    baselines = field(raw, "baselines")
    assert field(field(baselines, "every_flag"), "precision_floor") == 1 / 3