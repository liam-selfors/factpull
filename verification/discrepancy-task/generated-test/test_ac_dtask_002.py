# hotdocs-criterion: sha256:56cd81fe7f103c92482cab58184f0dc92f705534f0aff333b5db6420027ff2c5
import importlib.util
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


def _load_fact_ledger():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    return load_module(str(path), "fact_ledger")


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text('[output]\nduckdb_path = "fp.duckdb"\n', encoding="utf-8")
    db_path = w / "fp.duckdb"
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
    assert not (w / ".factpull" / "ledger").exists()
    return w


def _run(capsys, argv):
    capsys.readouterr()
    code = discrepancy_task.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def _block_first_lines(out):
    lines = out.splitlines()
    return [line for line in lines[:-1] if not line.startswith(" ")]


EXPECTED_DEFAULT = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)


def test_default_listing_exact(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    code, out, err = _run(capsys, ["discrepancies", "--workspace", str(w)])
    assert code == 0
    assert err == ""
    assert out == EXPECTED_DEFAULT


def test_kind_filter(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    code, out, err = _run(capsys, ["discrepancies", "--kind", "value_conflict", "--workspace", str(w)])
    assert code == 0
    assert err == ""
    lines = out.splitlines()
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"


def test_status_from_ledger_event(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    fact_ledger = _load_fact_ledger()
    ledger_dir = str(w / ".factpull" / "ledger")
    fact_ledger.append(ledger_dir, [], [], [{
        "event_id": "e1",
        "at": "2026-12-20T11:00:00Z",
        "discrepancy_id": "d1",
        "action": "resolved",
        "actor": discrepancy_task.default_actor(),
        "note": None,
        "value": "plastic",
        "fingerprint": "plastic|rubber",
    }])

    code, out, err = _run(capsys, ["discrepancies", "--all", "--workspace", str(w)])
    assert code == 0
    assert err == ""
    firsts = _block_first_lines(out)
    assert len(firsts) == 3
    assert firsts[0].startswith("d2  unstable  open")
    assert firsts[1].startswith("d1  value_conflict  resolved")
    assert firsts[2].startswith("d3  superseded  accepted")
    assert out.splitlines()[-1] == "3 discrepancies (all statuses)"

    code, out, err = _run(capsys, ["discrepancies", "--workspace", str(w)])
    assert code == 0
    assert err == ""
    firsts = _block_first_lines(out)
    assert len(firsts) == 1
    assert firsts[0].startswith("d2  ")
    assert out.splitlines()[-1] == "1 discrepancy"