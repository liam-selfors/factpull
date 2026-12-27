# hotdocs-criterion: sha256:336cf5d4596451b361e3b49d58fb87b11d86ea4c64db95b4c83c8729ccbbe60c
import hashlib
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _events(ledger_dir):
    fl = _fact_ledger()
    return list(field(fl.read(str(ledger_dir)), "events"))


def _expected_event_id(did, action, at):
    return hashlib.sha256((did + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + '"factpull.duckdb"' + "\n", encoding="utf-8"
    )
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute("SET TimeZone = 'UTC'")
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
    return w


def test_resolve_value_appends_one_event(workspace, capsys):
    w = workspace
    ledger_dir = w / ".factpull" / "ledger"
    assert not ledger_dir.exists()
    code = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", str(w)],
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"

    expected_id = _expected_event_id("d1", "resolved", "2026-12-20T12:00:00Z")
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id
    assert len(expected_id) == 16

    events = _events(ledger_dir)
    assert events == [
        {
            "event_id": expected_id,
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": "d1",
            "action": "resolved",
            "actor": discrepancy_task.default_actor(),
            "note": "meeting is final",
            "value": "plastic",
            "fingerprint": "plastic|rubber",
        }
    ]


def test_accept_reopen_and_unknown_id(workspace, capsys):
    w = workspace
    ledger_dir = w / ".factpull" / "ledger"
    fl = _fact_ledger()
    fl.append(
        str(ledger_dir),
        [],
        [],
        [
            {
                "event_id": _expected_event_id("d2", "opened", "2026-12-20T09:00:00Z"),
                "at": "2026-12-20T09:00:00Z",
                "discrepancy_id": "d2",
                "action": "opened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "true|x",
            }
        ],
    )

    code = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", str(w)],
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    events = _events(ledger_dir)
    assert len(events) == 2
    last = events[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"
    assert last["at"] == "2026-12-20T13:00:00Z"
    assert last["event_id"] == _expected_event_id("d2", "accepted", "2026-12-20T13:00:00Z")

    code = discrepancy_task.main(
        ["resolve", "--workspace", str(w), "--reopen", "d2"],
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    events = _events(ledger_dir)
    assert len(events) == 3
    last = events[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "reopened"

    before = _events(ledger_dir)
    code = discrepancy_task.main(["resolve", "d9", "--reopen", "--workspace", str(w)])
    out = capsys.readouterr()
    assert code == 1
    assert out.err == "factpull: no discrepancy d9\n"
    assert _events(ledger_dir) == before