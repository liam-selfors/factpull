# hotdocs-criterion: sha256:429684f00cb952f37fe7333609b388544b6c43999b14df45e4f96d9b900735a8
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
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "fact_ledger")


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr("facts.duckdb") + "\n", encoding="utf-8"
    )
    db_path = str(w / "facts.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, support BIGINT, runs BIGINT)"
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
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', "
            "'a.vtt, b.docx', 'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', 'true', "
            "'a.vtt', 'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 09:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', "
            "'a.vtt', 'Confirm.', NULL)"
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
    return str(w)


def test_event_id_is_sha256_prefix():
    expected = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected


def test_resolve_appends_one_audit_event(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    repo_root = tmp_path / "root"
    repo_root.mkdir()
    rr = str(repo_root)
    ledger_dir = os.path.join(w, ".factpull", "ledger")
    assert not os.path.exists(ledger_dir)
    fact_ledger = _fact_ledger()

    # Step 1: resolve d1 with a value
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", w],
        repo_root=rr,
        now="2026-12-20T12:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded resolved for d1. The next build applies it.\n"

    expected_id = hashlib.sha256("d1|resolved|2026-12-20T12:00:00Z".encode("utf-8")).hexdigest()[:16]
    assert discrepancy_task.event_id("d1", "resolved", "2026-12-20T12:00:00Z") == expected_id
    events = list(field(fact_ledger.read(ledger_dir), "events"))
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

    # Step 2: the ledger also holds an opened event for d2 with fingerprint "true|x"
    fact_ledger.append(
        ledger_dir,
        [],
        [],
        [
            {
                "event_id": hashlib.sha256("d2|opened|2026-12-20T09:00:00Z".encode("utf-8")).hexdigest()[:16],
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
    before = len(field(fact_ledger.read(ledger_dir), "events"))
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", w],
        repo_root=rr,
        now="2026-12-20T13:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded accepted for d2. The next build applies it.\n"
    events = list(field(fact_ledger.read(ledger_dir), "events"))
    assert len(events) == before + 1
    last = events[-1]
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

    # Step 3: ID after the options
    before = len(events)
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["resolve", "--workspace", w, "--reopen", "d2"],
        repo_root=rr,
        now="2026-12-20T14:00:00Z",
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Recorded reopened for d2. The next build applies it.\n"
    events = list(field(fact_ledger.read(ledger_dir), "events"))
    assert len(events) == before + 1
    assert events[-1]["discrepancy_id"] == "d2"
    assert events[-1]["action"] == "reopened"

    # Step 4: unknown discrepancy id
    before_events = list(events)
    capsys.readouterr()
    rc = discrepancy_task.main(["resolve", "d9", "--reopen", "--workspace", w], repo_root=rr)
    out = capsys.readouterr()
    assert rc == 1
    assert out.err == "factpull: no discrepancy d9\n"
    assert out.out == ""
    assert list(field(fact_ledger.read(ledger_dir), "events")) == before_events