# hotdocs-criterion: sha256:78212138a5d1a29408d7ce36a4de450ae4fe680c960097bedd37a1ae8d580bdf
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


def _load_fact_ledger():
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


def _build_workspace(w):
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


def _blocks_first_lines(out):
    lines = out.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    return [ln for ln in lines[:-1] if ln and not ln.startswith(" ")], lines[-1]


def test_ac_dtask_002_listing(tmp_path, capsys):
    w = tmp_path / "w"
    w.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    _build_workspace(w)
    assert not (w / ".factpull" / "ledger").exists()
    ws = str(w)
    rr = str(repo_root)

    capsys.readouterr()
    rc = discrepancy_task.main(["discrepancies", "--workspace", ws], repo_root=rr)
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    assert captured.out == (
        'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
        '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
        'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
        '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
    )

    rc = discrepancy_task.main(
        ["discrepancies", "--kind", "value_conflict", "--workspace", ws], repo_root=rr
    )
    captured = capsys.readouterr()
    assert rc == 0
    out_lines = captured.out.split("\n")
    assert out_lines[-1] == ""
    out_lines = out_lines[:-1]
    assert out_lines[0].startswith("d1  value_conflict  open")
    assert out_lines[-1] == "1 discrepancy"

    fact_ledger = _load_fact_ledger()
    fact_ledger.append(
        os.path.join(ws, ".factpull", "ledger"),
        [],
        [],
        [
            {
                "event_id": "e1",
                "at": "2026-12-20T11:00:00Z",
                "discrepancy_id": "d1",
                "action": "resolved",
                "actor": "person:cli",
                "note": None,
                "value": "plastic",
                "fingerprint": "plastic|rubber",
            }
        ],
    )

    rc = discrepancy_task.main(["discrepancies", "--all", "--workspace", ws], repo_root=rr)
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    firsts, last = _blocks_first_lines(captured.out)
    assert len(firsts) == 3
    assert firsts[0].startswith("d2  unstable  open")
    assert firsts[1].startswith("d1  value_conflict  resolved")
    assert firsts[2].startswith("d3  superseded  accepted")
    assert last == "3 discrepancies (all statuses)"

    rc = discrepancy_task.main(["discrepancies", "--workspace", ws], repo_root=rr)
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    firsts, last = _blocks_first_lines(captured.out)
    assert len(firsts) == 1
    assert firsts[0].startswith("d2  ")
    assert captured.out.startswith(
        'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
        '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    )
    assert last == "1 discrepancy"