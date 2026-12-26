# hotdocs-criterion: sha256:d09fc4b9b0b6e99891db69cd598c93fe8ef3ed83c36ae573179ac401a2d29eee
import json
import os
import stat
import sys

import duckdb

import build_task


TARGET = {
    "kind": "cell",
    "source_id": "sources/forecast.csv",
    "table": "forecast",
    "row_key": "ALD-1",
    "column": "value",
    "stated_value": "10000",
}

CORRECTED = {
    "correction_id": "x1",
    "at": "2026-12-26T10:00:00Z",
    "action": "corrected",
    "actor": "person:liam",
    "note": "per invoice",
    "verb": "source_wrong",
    "value": "1000",
    "target": TARGET,
}

CORRECTION_COLUMNS = [
    "correction_id", "verb", "actor", "corrected_at", "note", "target",
    "source_id", "stated_value", "value", "status", "reason",
]


def write_template(tmp_path, with_correction):
    template = tmp_path / "template.duckdb"
    for p in (template, tmp_path / "template.duckdb.wal"):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute('CREATE TABLE main."forecast" ("contract_id" VARCHAR, "value" VARCHAR)')
        if with_correction:
            cols = ", ".join('"' + c + '" VARCHAR' for c in CORRECTION_COLUMNS)
            con.execute('CREATE TABLE main."correction" (' + cols + ")")
    finally:
        con.close()


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, monkeypatch, csv_text):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "forecast.csv").write_text(csv_text, encoding="utf-8")
    write_template(tmp_path, with_correction=False)
    script = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    return w, db


def append_record(w, record):
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    with open(ledger / "corrections.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def run_build(capsys, w, force=False):
    capsys.readouterr()
    argv = ["build"]
    if force:
        argv.append("--force")
    argv += ["--workspace", str(w)]
    rc = build_task.main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def query(db, sql, params=()):
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(sql, list(params)).fetchall()
    finally:
        con.close()


def forecast_value(db):
    rows = query(db, 'SELECT "value" FROM main."forecast" WHERE "contract_id" = ?', ["ALD-1"])
    assert len(rows) == 1, rows
    return str(rows[0][0])


def value_location(db):
    rows = query(
        db,
        'SELECT "location" FROM main."factpull_provenance" '
        'WHERE "entity" = ? AND "entity_key" = ? AND "field" = ?',
        ["forecast", "ALD-1", "value"],
    )
    assert len(rows) == 1, rows
    return rows[0][0]


def correction_rows(db):
    return query(
        db,
        'SELECT "correction_id", "status", "reason" FROM main."correction"',
    )


def model_entity_names(w):
    path = w / "model" / "models" / "factpull.yml"
    text = path.read_text(encoding="utf-8")
    names = []
    in_entities = False
    for line in text.splitlines():
        if line.startswith("entities:"):
            in_entities = True
            continue
        if in_entities and line.startswith("- name: "):
            names.append(line[len("- name: "):].strip().strip("'\""))
    return names


def first_build_without_corrections(tmp_path, monkeypatch, capsys, csv_text):
    w, db = make_workspace(tmp_path, monkeypatch, csv_text)
    rc, out, err = run_build(capsys, w)
    assert rc == 0, out + err
    assert not any(line.startswith("Corrections:") for line in out.splitlines()), out
    names = model_entity_names(w)
    assert "forecast" in names, names
    assert "correction" not in names, names
    return w, db


def assert_applied(rc, out, err, db):
    assert rc == 0, out + err
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in out.splitlines(), out
    assert forecast_value(db) == "1000"
    loc = value_location(db)
    assert loc.endswith("; corrected x1 by person:liam at 2026-12-26T10:00:00Z"), loc
    rows = correction_rows(db)
    assert len(rows) == 1, rows
    assert rows[0][0] == "x1"
    assert rows[0][1] == "applied"


def test_correction_applied_then_withdrawn(tmp_path, monkeypatch, capsys):
    w, db = first_build_without_corrections(
        tmp_path, monkeypatch, capsys, "contract_id,value\nALD-1,10000\n"
    )

    write_template(tmp_path, with_correction=True)
    append_record(w, CORRECTED)

    rc, out, err = run_build(capsys, w)
    assert_applied(rc, out, err, db)

    rc, out, err = run_build(capsys, w, force=True)
    assert_applied(rc, out, err, db)

    withdrawn = dict(CORRECTED)
    withdrawn["action"] = "withdrawn"
    withdrawn["at"] = "2026-12-26T11:00:00Z"
    append_record(w, withdrawn)

    rc, out, err = run_build(capsys, w, force=True)
    assert rc == 0, out + err
    assert forecast_value(db) == "10000"
    rows = correction_rows(db)
    assert len(rows) == 1, rows
    assert rows[0][0] == "x1"
    assert rows[0][1] == "withdrawn"
    assert "Corrections: 0 applied, 0 not applied, 0 disputed" in out.splitlines(), out


def test_correction_not_applied_source_now_agrees(tmp_path, monkeypatch, capsys):
    w, db = first_build_without_corrections(
        tmp_path, monkeypatch, capsys, "contract_id,value\nALD-1,10000\n"
    )
    write_template(tmp_path, with_correction=True)
    append_record(w, CORRECTED)
    (w / "sources" / "forecast.csv").write_text("contract_id,value\nALD-1,1000\n", encoding="utf-8")

    rc, out, err = run_build(capsys, w)
    assert rc == 0, out + err
    rows = correction_rows(db)
    assert len(rows) == 1, rows
    assert rows[0][0] == "x1"
    assert rows[0][1] == "not_applied"
    assert rows[0][2] == "source_now_agrees"
    assert "  x1 sources/forecast.csv: source_now_agrees" in out.splitlines(), out


def test_correction_not_applied_source_now_states(tmp_path, monkeypatch, capsys):
    w, db = first_build_without_corrections(
        tmp_path, monkeypatch, capsys, "contract_id,value\nALD-1,10000\n"
    )
    write_template(tmp_path, with_correction=True)
    append_record(w, CORRECTED)
    (w / "sources" / "forecast.csv").write_text("contract_id,value\nALD-1,12000\n", encoding="utf-8")

    rc, out, err = run_build(capsys, w)
    assert rc == 0, out + err
    rows = correction_rows(db)
    assert len(rows) == 1, rows
    assert rows[0][0] == "x1"
    assert rows[0][1] == "not_applied"
    assert rows[0][2] == "source_now_states 12000"
    assert forecast_value(db) == "12000"