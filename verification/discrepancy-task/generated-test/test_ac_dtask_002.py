# hotdocs-criterion: sha256:ff8b13aa152dc1c9072d59ce7575eb0b668cc73161d259d6415cfbca3c245c01
"""AC-DTASK-002: `discrepancies` lists discrepancies as text, with ledger statuses."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


EXPECTED_OPEN = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)

EXPECTED_D2_ONLY = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    '1 discrepancy\n'
)

EVENT = {
    "event_id": "e1",
    "at": "2026-12-20T11:00:00Z",
    "discrepancy_id": "d1",
    "action": "resolved",
    "actor": "person:cli",
    "note": None,
    "value": "plastic",
    "fingerprint": "plastic|rubber",
}


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _real_fact_ledger():
    gen = next(
        (p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is None:
        return None
    base = gen / "fact-ledger"
    for path in (base / "fact_ledger.py", base / "fact_ledger" / "__init__.py"):
        if path.is_file():
            existing = sys.modules.get("fact_ledger")
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
            return load_module(str(path), "fact_ledger")
    return None


def _append_event(workspace, event):
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    fact_ledger = _real_fact_ledger()
    if fact_ledger is not None:
        fact_ledger.append(ledger_dir, [], [], [event])
        return
    # The documented on-disk form of what append writes.
    os.makedirs(ledger_dir, exist_ok=True)
    for name in ("runs.jsonl", "observations.jsonl"):
        with open(os.path.join(ledger_dir, name), "a", encoding="utf-8"):
            pass
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        '[output]\nduckdb_path = "facts.duckdb"\n', encoding="utf-8"
    )
    con = duckdb.connect(str(w / "facts.duckdb"))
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
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', "
            "'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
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
    return str(w)


def _block_heads(lines):
    return [line for line in lines[:-1] if not line.startswith(" ")]


def test_lists_open_discrepancies_as_text(workspace, capsys):
    capsys.readouterr()
    code = discrepancy_task.main(["discrepancies", "--workspace", workspace])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert captured.out == EXPECTED_OPEN


def test_kind_filter(workspace, capsys):
    capsys.readouterr()
    discrepancy_task.main(
        ["discrepancies", "--kind", "value_conflict", "--workspace", workspace]
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines, "expected output on stdout"
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"


def test_status_from_latest_ledger_event(workspace, capsys):
    _append_event(workspace, dict(EVENT))
    capsys.readouterr()

    discrepancy_task.main(["discrepancies", "--all", "--workspace", workspace])
    lines = capsys.readouterr().out.splitlines()
    assert lines, "expected output on stdout"
    heads = _block_heads(lines)
    assert len(heads) == 3
    assert heads[0].startswith("d2  unstable  open")
    assert heads[1].startswith("d1  value_conflict  resolved")
    assert heads[2].startswith("d3  superseded  accepted")
    assert lines[-1] == "3 discrepancies (all statuses)"

    discrepancy_task.main(["discrepancies", "--workspace", workspace])
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines, "expected output on stdout"
    heads = _block_heads(lines)
    assert len(heads) == 1
    assert heads[0].startswith("d2  unstable  open")
    assert lines[-1] == "1 discrepancy"
    assert out == EXPECTED_D2_ONLY