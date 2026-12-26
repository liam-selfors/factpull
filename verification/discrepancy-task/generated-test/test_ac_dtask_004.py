# hotdocs-criterion: sha256:c88e05e6c1f3f9c6def2368bc6a86ead8ff0910702c32045f56c647d038fdb35
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    base = _tool_root() / "gen" / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text('[output]\nduckdb_path = "f.duckdb"\n', encoding="utf-8")
    db = w / "f.duckdb"
    con = duckdb.connect(str(db))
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
    return w


def _expected_event_id(discrepancy_id, action, at):
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def test_event_id_is_sha256_prefix():
    expected = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected


def test_resolve_appends_one_audit_event(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    ledger_dir = str(w / ".factpull" / "ledger")
    assert not os.path.exists(ledger_dir)
    repo_root = str(_tool_root())
    fl = _fact_ledger()

    # Step 1: resolve d1 with a value.
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", str(w)],
        repo_root=repo_root,
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"

    events = list(field(fl.read(ledger_dir), "events"))
    expected_id = _expected_event_id("d1", "resolved", "2026-12-20T12:00:00Z")
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id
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

    # Step 2: ledger also holds an opened event for d2 with fingerprint "true|x".
    fl.append(
        ledger_dir,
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
    before = len(list(field(fl.read(ledger_dir), "events")))

    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", str(w)],
        repo_root=repo_root,
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = list(field(fl.read(ledger_dir), "events"))
    assert len(events) == before + 1
    last = events[-1]
    assert field(last, "discrepancy_id") == "d2"
    assert field(last, "action") == "accepted"
    assert field(last, "actor") == "agent:checker"
    assert field(last, "note") is None
    assert field(last, "value") is None
    assert field(last, "fingerprint") == "true|x"

    # Step 3: ID after the options.
    before = len(events)
    rc = discrepancy_task.main(
        ["resolve", "--workspace", str(w), "--reopen", "d2"],
        repo_root=repo_root,
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    events = list(field(fl.read(ledger_dir), "events"))
    assert len(events) == before + 1
    last = events[-1]
    assert field(last, "discrepancy_id") == "d2"
    assert field(last, "action") == "reopened"

    # Step 4: unknown discrepancy.
    before = len(events)
    rc = discrepancy_task.main(
        ["resolve", "d9", "--reopen", "--workspace", str(w)],
        repo_root=repo_root,
    )
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    events = list(field(fl.read(ledger_dir), "events"))
    assert len(events) == before