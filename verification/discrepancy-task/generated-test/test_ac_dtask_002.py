# hotdocs-criterion: sha256:e5b7d7f19f342191fb15dc0e0fb64a370adbe7ead08dd0d6ac9bd1e0a3ee3741
import importlib.util
import os
import sys
from pathlib import Path

import duckdb

import discrepancy_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    return load_module(str(path), "fact_ledger")


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text('[output]\nduckdb_path = "factpull.duckdb"\n', encoding="utf-8")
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
            "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', "
            "CAST('2026-12-20 10:00:00+00' AS TIMESTAMPTZ))"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "CAST('2026-12-20 09:00:00+00' AS TIMESTAMPTZ))"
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
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
            ["o1", "a.vtt", "a.vtt#3", "chars 0-7", "Plastic.", "0.9"],
        )
        con.execute(
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
            ["o2", "b.docx", None, "chars 5-11", "rubber", "0.8"],
        )
        con.execute(
            "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
            ["o3", "a.vtt", "a.vtt#9", "chars 9-15", "yellow", "0.6"],
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        for d, o in [("d1", "o2"), ("d1", "o1"), ("d2", "o3"), ("d3", "o1")]:
            con.execute("INSERT INTO main.discrepancy_observation VALUES (?, ?)", [d, o])
    finally:
        con.close()
    return w


def _run(argv, capsys):
    capsys.readouterr()
    code = discrepancy_task.main(argv, repo_root=str(_gen_dir().parent))
    out, err = capsys.readouterr()
    return code, out, err


def _block_heads(out):
    lines = out.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    return [ln for ln in lines[:-1] if not ln.startswith(" ")], lines[-1]


def test_ac_dtask_002_listing(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    ws = str(w)
    assert not (w / ".factpull" / "ledger").exists()

    code, out, err = _run(["discrepancies", "--workspace", ws], capsys)
    expected = (
        'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
        '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
        'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
        '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
    )
    assert code == 0
    assert err == ""
    assert out == expected

    code, out, err = _run(["discrepancies", "--kind", "value_conflict", "--workspace", ws], capsys)
    assert code == 0
    lines = out.rstrip("\n").split("\n")
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"

    fact_ledger = _load_fact_ledger()
    ledger_dir = os.path.join(ws, ".factpull", "ledger")
    fact_ledger.append(
        ledger_dir,
        [],
        [],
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

    code, out, err = _run(["discrepancies", "--all", "--workspace", ws], capsys)
    assert code == 0
    heads, last = _block_heads(out)
    assert len(heads) == 3
    assert heads[0].startswith("d2  unstable  open")
    assert heads[1].startswith("d1  value_conflict  resolved")
    assert heads[2].startswith("d3  superseded  accepted")
    assert last == "3 discrepancies (all statuses)"

    code, out, err = _run(["discrepancies", "--workspace", ws], capsys)
    assert code == 0
    heads, last = _block_heads(out)
    assert len(heads) == 1
    assert heads[0].startswith("d2  ")
    assert last == "1 discrepancy"