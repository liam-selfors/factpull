# hotdocs-criterion: sha256:258ff43f6f7763d234ff3d2a3412ba08cc129c6a43c21bb3a0dddec3cff75653
import importlib.util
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


def _gen_dir():
    return next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")


def _repo_root():
    return str(_gen_dir().parent)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_workspace(tmp_path):
    w = tmp_path / "w"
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
            "TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00')"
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


def _run(argv):
    return discrepancy_task.main(argv, repo_root=_repo_root())


def _blocks(lines):
    blocks = []
    for line in lines:
        if line.startswith("  "):
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return blocks


EXPECTED = (
    'd2  unstable  open  risk "Yellow"\n  values: true\n  check: Seen in 1 of 2 passes.\n'
    '  evidence: a.vtt [message a.vtt#9]: "yellow"\n'
    'd1  value_conflict  open  decision "Case" material\n  values: plastic / rubber\n  check: Values differ.\n'
    '  evidence: a.vtt [message a.vtt#3]: "Plastic."\n  evidence: b.docx [chars 5-11]: "rubber"\n2 discrepancies\n'
)


def test_lists_open_discrepancies_exactly(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    code = _run(["discrepancies", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    assert out == EXPECTED


def test_kind_filter(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    code = _run(["discrepancies", "--kind", "value_conflict", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.splitlines()
    assert lines[0].startswith("d1  value_conflict  open")
    assert lines[-1] == "1 discrepancy"


def test_status_from_latest_ledger_event(tmp_path, capsys):
    w = _make_workspace(tmp_path)
    fact_ledger = _load_dependency("fact-ledger")
    ledger_dir = str(w / ".factpull" / "ledger")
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

    code = _run(["discrepancies", "--all", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.splitlines()
    assert lines[-1] == "3 discrepancies (all statuses)"
    blocks = _blocks(lines[:-1])
    assert len(blocks) == 3
    assert blocks[0][0].startswith("d2  unstable  open")
    assert blocks[1][0].startswith("d1  value_conflict  resolved")
    assert blocks[2][0].startswith("d3  superseded  accepted")

    code = _run(["discrepancies", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.splitlines()
    assert lines[-1] == "1 discrepancy"
    blocks = _blocks(lines[:-1])
    assert len(blocks) == 1
    assert blocks[0][0].startswith("d2  ")
    assert blocks[0] == [
        'd2  unstable  open  risk "Yellow"',
        "  values: true",
        "  check: Seen in 1 of 2 passes.",
        '  evidence: a.vtt [message a.vtt#9]: "yellow"',
    ]