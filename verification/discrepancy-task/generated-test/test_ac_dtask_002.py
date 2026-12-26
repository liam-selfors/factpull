# hotdocs-criterion: sha256:77e383accdd23530b273b278a9eaa793c641bbc31b3fb17a7a123a8d5341f157
import importlib.util
import json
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
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


EXPECTED_OPEN = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    db_path = w / "facts.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(str(db_path)) + "\n", encoding="utf-8"
    )
    con = duckdb.connect(str(db_path))
    try:
        con.execute("SET TimeZone = 'UTC'")
    except Exception:
        pass
    con.execute(
        "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, support BIGINT, runs BIGINT)"
    )
    con.execute(
        "INSERT INTO main.claim VALUES "
        "('k1', 'attribute', 'decision', 'Case', 'material', NULL, 'plastic', 2, 2), "
        "('k2', 'entity', 'risk', 'Yellow', NULL, NULL, 'true', 1, 2)"
    )
    con.execute(
        "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
        "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, opened_at TIMESTAMPTZ)"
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
    con.execute("CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)")
    con.execute(
        "INSERT INTO main.discrepancy_observation VALUES "
        "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
    )
    con.close()
    assert not (w / ".factpull" / "ledger").exists()
    return str(w)


def block_heads(out):
    lines = out.splitlines()
    return [ln for ln in lines[:-1] if not ln.startswith(" ")]


def test_lists_open_discrepancies_exactly(workspace, capsys):
    rc = discrepancy_task.main(["discrepancies", "--workspace", workspace])
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    assert captured.out == EXPECTED_OPEN


def test_kind_filter(workspace, capsys):
    rc = discrepancy_task.main(["discrepancies", "--kind", "value_conflict", "--workspace", workspace])
    captured = capsys.readouterr()
    assert rc == 0
    lines = captured.out.splitlines()
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"


def test_status_from_latest_ledger_event(workspace, capsys):
    fact_ledger = load_fact_ledger()
    ledger_dir = str(Path(workspace) / ".factpull" / "ledger")
    fact_ledger.append(ledger_dir, [], [], [{
        "event_id": "e1", "at": "2026-12-20T11:00:00Z", "discrepancy_id": "d1", "action": "resolved",
        "actor": discrepancy_task.default_actor(), "note": None, "value": "plastic",
        "fingerprint": "plastic|rubber",
    }])

    rc = discrepancy_task.main(["discrepancies", "--all", "--workspace", workspace])
    captured = capsys.readouterr()
    assert rc == 0
    heads = block_heads(captured.out)
    assert len(heads) == 3
    assert heads[0].startswith("d2  unstable  open")
    assert heads[1].startswith("d1  value_conflict  resolved")
    assert heads[2].startswith("d3  superseded  accepted")
    assert captured.out.splitlines()[-1] == "3 discrepancies (all statuses)"

    rc = discrepancy_task.main(["discrepancies", "--workspace", workspace])
    captured = capsys.readouterr()
    assert rc == 0
    heads = block_heads(captured.out)
    assert len(heads) == 1
    assert heads[0].startswith("d2  ")
    assert captured.out.splitlines()[-1] == "1 discrepancy"