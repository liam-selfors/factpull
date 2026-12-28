# hotdocs-criterion: sha256:ce8d52f62a2bc04169207afe9d0fab260ab7efa648a7d0e66e3d63a49a4a65c0
"""AC-DTASK-002: `discrepancies` lists discrepancies with statuses from the
latest ledger event, filtered, ordered and printed as text."""

import importlib.util
import os
import sys
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_fact_ledger():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    return load_module(str(path), "fact_ledger")


EXPECTED_DEFAULT = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    run_dir = tmp_path / "cwd"
    run_dir.mkdir()
    monkeypatch.chdir(run_dir)

    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + '"' + "factpull.duckdb" + '"' + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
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
            "INSERT INTO main.observation VALUES ('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES ('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8)"
        )
        con.execute(
            "INSERT INTO main.observation VALUES ('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        for d, o in [("d1", "o2"), ("d1", "o1"), ("d2", "o3"), ("d3", "o1")]:
            con.execute("INSERT INTO main.discrepancy_observation VALUES (?, ?)", [d, o])
    finally:
        con.close()

    assert not (w / ".factpull" / "ledger").exists()
    return w


def run(argv, capsys):
    capsys.readouterr()
    code = discrepancy_task.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def headers(out):
    lines = out.split("\n")
    assert lines[-1] == ""
    body = lines[:-2]
    return [line for line in body if not line.startswith(" ")]


def last_line(out):
    assert out.endswith("\n")
    return out[:-1].split("\n")[-1]


def test_default_listing_is_exact(workspace, capsys):
    code, out, err = run(["discrepancies", "--workspace", str(workspace)], capsys)
    assert code == 0
    assert err == ""
    assert out == EXPECTED_DEFAULT


def test_kind_filter(workspace, capsys):
    code, out, err = run(
        ["discrepancies", "--kind", "value_conflict", "--workspace", str(workspace)], capsys
    )
    assert code == 0
    assert err == ""
    assert out.split("\n")[0].startswith("d1  value_conflict  open")
    assert last_line(out) == "1 discrepancy"


def test_status_from_latest_ledger_event(workspace, capsys):
    fact_ledger = load_fact_ledger()
    ledger_dir = os.path.join(str(workspace), ".factpull", "ledger")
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

    code, out, err = run(["discrepancies", "--all", "--workspace", str(workspace)], capsys)
    assert code == 0
    assert err == ""
    hs = headers(out)
    assert len(hs) == 3, out
    assert hs[0].startswith("d2  unstable  open")
    assert hs[1].startswith("d1  value_conflict  resolved")
    assert hs[2].startswith("d3  superseded  accepted")
    assert last_line(out) == "3 discrepancies (all statuses)"

    code, out, err = run(["discrepancies", "--workspace", str(workspace)], capsys)
    assert code == 0
    assert err == ""
    hs = headers(out)
    assert len(hs) == 1, out
    assert hs[0].startswith("d2  unstable  open")
    assert out.startswith(
        'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
        '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    )
    assert last_line(out) == "1 discrepancy"