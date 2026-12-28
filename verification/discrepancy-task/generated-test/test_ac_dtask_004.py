# hotdocs-criterion: sha256:2765fce3815362f00f97ab9ca278cc2a4a759d1a6afd12800b81428613d2edd9
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_path(base):
    flat = base / "fact_ledger.py"
    if flat.is_file():
        return flat
    pkg = base / "fact_ledger" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def fact_ledger():
    path = None
    local = Path(os.getcwd()) / "gen" / "fact-ledger"
    if local.is_dir():
        path = _dep_path(local)
    if path is None:
        gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
        path = _dep_path(gen / "fact-ledger")
    assert path is not None, "fact-ledger module not found"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == Path(path).resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def make_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text('[output]\nduckdb_path = "factpull.duckdb"\n', encoding="utf-8")
    db = str(w / "factpull.duckdb")
    con = duckdb.connect(db)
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
            "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 09:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', "
            "'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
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
    return w


def ledger_dir(w):
    return str(w / ".factpull" / "ledger")


def events(w):
    return list(field(fact_ledger().read(ledger_dir(w)), "events"))


def seed_d2_opened(w):
    fl = fact_ledger()
    ev = {
        "event_id": hashlib.sha256("d2|opened|2026-12-20T09:00:00Z".encode("utf-8")).hexdigest()[:16],
        "at": "2026-12-20T09:00:00Z",
        "discrepancy_id": "d2",
        "action": "opened",
        "actor": "rule:detector",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    }
    fl.append(ledger_dir(w), [], [], [ev])


def test_resolve_value_appends_one_event(tmp_path, capsys):
    w = make_workspace(tmp_path)
    assert not (w / ".factpull" / "ledger").exists()
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", str(w)],
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"
    expected_id = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id
    assert events(w) == [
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


def test_resolve_accept_reuses_last_fingerprint(tmp_path, capsys):
    w = make_workspace(tmp_path)
    seed_d2_opened(w)
    before = len(events(w))
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", str(w)],
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == "Recorded accepted for d2. The next build applies it.\n"
    evs = events(w)
    assert len(evs) == before + 1
    last = evs[-1]
    assert last["discrepancy_id"] == "d2"
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"
    assert last["at"] == "2026-12-20T13:00:00Z"
    assert last["event_id"] == hashlib.sha256(
        "d2|accepted|2026-12-20T13:00:00Z".encode("utf-8")
    ).hexdigest()[:16]


def test_resolve_reopen_with_id_after_options(tmp_path, capsys):
    w = make_workspace(tmp_path)
    seed_d2_opened(w)
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", str(w)],
        now="2026-12-20T13:00:00Z",
    )
    assert rc == 0
    capsys.readouterr()
    before = len(events(w))
    rc = discrepancy_task.main(
        ["resolve", "--workspace", str(w), "--reopen", "d2"],
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == "Recorded reopened for d2. The next build applies it.\n"
    evs = events(w)
    assert len(evs) == before + 1
    assert evs[-1]["discrepancy_id"] == "d2"
    assert evs[-1]["action"] == "reopened"


def test_resolve_unknown_id_records_nothing(tmp_path, capsys):
    w = make_workspace(tmp_path)
    seed_d2_opened(w)
    before = events(w)
    rc = discrepancy_task.main(["resolve", "d9", "--reopen", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    assert out.out == ""
    assert events(w) == before