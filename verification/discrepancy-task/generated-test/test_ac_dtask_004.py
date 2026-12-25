# hotdocs-criterion: sha256:cdc6800098b2c8eb2fe0adfcfa64c8121c94e28f2fe42ed70bd3b95a6d6d3501
"""Acceptance test for AC-DTASK-004 (covers R-DTASK-003): resolve appends exactly
one audit event with the documented fields, fingerprint and event id, and prints
its confirmation."""

import hashlib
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger():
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


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + '"' + "data.duckdb" + '"' + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "data.duckdb")
    con = duckdb.connect(db_path)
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
    return str(w)


def _repo_root(tmp_path):
    # A fresh repo_root without gen/ so the tool's own dependency copies are used.
    root = tmp_path / "repo"
    root.mkdir()
    return str(root)


def _expected_event_id(discrepancy_id, action, at):
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def _events(ledger_dir):
    fl = _fact_ledger()
    return list(field(fl.read(ledger_dir), "events"))


def test_event_id_is_sha256_prefix():
    expected = _expected_event_id("d1", "resolved", "2026-12-20T12:00:00Z")
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected
    assert len(expected) == 16


def test_resolve_value_appends_one_event(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    repo_root = _repo_root(tmp_path)
    ledger_dir = os.path.join(w, ".factpull", "ledger")
    assert not os.path.exists(ledger_dir)

    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded resolved for d1. The next build applies it.\n"

    events = _events(ledger_dir)
    expected = [
        {
            "event_id": _expected_event_id("d1", "resolved", "2026-12-20T12:00:00Z"),
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": "d1",
            "action": "resolved",
            "actor": "person:cli",
            "note": "meeting is final",
            "value": "plastic",
            "fingerprint": "plastic|rubber",
        }
    ]
    assert [dict(e) for e in events] == expected
    assert field(events[0], "event_id") == discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z")


def test_resolve_accept_reopen_and_unknown_id(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    repo_root = _repo_root(tmp_path)
    ledger_dir = os.path.join(w, ".factpull", "ledger")

    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err

    fl = _fact_ledger()
    opened = {
        "event_id": _expected_event_id("d2", "opened", "2026-12-20T12:30:00Z"),
        "at": "2026-12-20T12:30:00Z",
        "discrepancy_id": "d2",
        "action": "opened",
        "actor": "rule:detector",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    }
    fl.append(ledger_dir, [], [], [opened])
    assert len(_events(ledger_dir)) == 2

    # --accept with an explicit actor
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", w],
        repo_root=repo_root,
        now="2026-12-20T13:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded accepted for d2. The next build applies it.\n"
    events = _events(ledger_dir)
    assert len(events) == 3
    last = events[-1]
    assert field(last, "discrepancy_id") == "d2"
    assert field(last, "action") == "accepted"
    assert field(last, "actor") == "agent:checker"
    assert field(last, "note") is None
    assert field(last, "value") is None
    assert field(last, "fingerprint") == "true|x"
    assert field(last, "at") == "2026-12-20T13:00:00Z"
    assert field(last, "event_id") == _expected_event_id("d2", "accepted", "2026-12-20T13:00:00Z")

    # --reopen with the ID after the options
    rc = discrepancy_task.main(
        ["resolve", "--workspace", w, "--reopen", "d2"],
        repo_root=repo_root,
        now="2026-12-20T14:00:00Z",
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out == "Recorded reopened for d2. The next build applies it.\n"
    events = _events(ledger_dir)
    assert len(events) == 4
    last = events[-1]
    assert field(last, "discrepancy_id") == "d2"
    assert field(last, "action") == "reopened"

    # unknown discrepancy id
    before = [dict(e) for e in _events(ledger_dir)]
    rc = discrepancy_task.main(
        ["resolve", "d9", "--reopen", "--workspace", w],
        repo_root=repo_root,
    )
    out, err = capsys.readouterr()
    assert rc == 1
    assert err == "factpull: no discrepancy d9\n"
    assert out == ""
    after = [dict(e) for e in _events(ledger_dir)]
    assert after == before