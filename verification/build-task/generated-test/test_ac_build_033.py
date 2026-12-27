# hotdocs-criterion: sha256:cca08c3e399639dfb5a66455789d7fbd7d7424d400dd62bd672f5cc27d6b3700
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TARGET = {
    "kind": "cell",
    "source_id": "sources/forecast.csv",
    "table": "forecast",
    "row_key": "ALD-1",
    "column": "value",
    "stated_value": "10000",
}


def record(action, at):
    return {
        "correction_id": "x1",
        "at": at,
        "action": action,
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1000",
        "target": dict(TARGET),
    }


def append_records(w, records):
    ledger = os.path.join(w, ".factpull", "ledger")
    os.makedirs(ledger, exist_ok=True)
    with open(os.path.join(ledger, "corrections.jsonl"), "a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def create_forecast_table(template):
    con = duckdb.connect(template)
    try:
        con.execute('CREATE TABLE main."forecast" ("contract_id" VARCHAR, "value" VARCHAR)')
    finally:
        con.close()


def create_correction_table(template):
    con = duckdb.connect(template)
    try:
        con.execute(
            'CREATE TABLE main."correction" ('
            '"correction_id" VARCHAR, "verb" VARCHAR, "actor" VARCHAR, '
            '"corrected_at" TIMESTAMPTZ, "note" VARCHAR, "target" VARCHAR, '
            '"source_id" VARCHAR, "stated_value" VARCHAR, "value" VARCHAR, '
            '"status" VARCHAR, "reason" VARCHAR)'
        )
    finally:
        con.close()


def make_workspace(tmp_path, monkeypatch, csv_text):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "forecast.csv").write_text(csv_text, encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = str(tmp_path / "template.duckdb")
    log = str(tmp_path / "dmt.log")
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    return str(w), duckdb_path, template


def forecast_value(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            'SELECT "value" FROM main."forecast" WHERE "contract_id" = ?', ["ALD-1"]
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    return None if rows[0][0] is None else str(rows[0][0])


def provenance_locations(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT location FROM main.factpull_provenance "
            "WHERE entity = 'forecast' AND entity_key = 'ALD-1' AND field = 'value'"
        ).fetchall()
    finally:
        con.close()
    return [r[0] for r in rows]


def correction_rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            'SELECT "correction_id", "status", "reason" FROM main."correction"'
        ).fetchall()
    finally:
        con.close()
    return rows


def model_has_correction_entity(w):
    path = os.path.join(w, "model", "models", "factpull.yml")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return re.search(r"^- name: '?correction'?\s*$", text, re.MULTILINE) is not None


def lines_of(out):
    return out.splitlines()


def assert_applied(duckdb_path, out):
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in lines_of(out)
    assert forecast_value(duckdb_path) == "1000"
    locs = provenance_locations(duckdb_path)
    assert len(locs) == 1
    assert locs[0].endswith("; corrected x1 by person:liam at 2026-12-26T10:00:00Z")
    rows = correction_rows(duckdb_path)
    assert len(rows) == 1
    assert rows[0][0] == "x1"
    assert rows[0][1] == "applied"


def test_cell_correction_applied_reapplied_and_withdrawn(tmp_path, monkeypatch, capsys):
    w, duckdb_path, template = make_workspace(
        tmp_path, monkeypatch, "contract_id,value\nALD-1,10000\n"
    )
    create_forecast_table(template)

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0
    assert not any(line.startswith("Corrections:") for line in lines_of(out))
    assert not model_has_correction_entity(w)
    assert forecast_value(duckdb_path) == "10000"

    append_records(w, [record("corrected", "2026-12-26T10:00:00Z")])
    create_correction_table(template)

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0, out
    assert_applied(duckdb_path, out)

    code = build_task.main(["build", "--force", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0, out
    assert_applied(duckdb_path, out)

    append_records(w, [record("withdrawn", "2026-12-26T11:00:00Z")])
    code = build_task.main(["build", "--force", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0, out
    assert forecast_value(duckdb_path) == "10000"
    rows = correction_rows(duckdb_path)
    assert len(rows) == 1
    assert rows[0][0] == "x1"
    assert rows[0][1] == "withdrawn"
    assert "Corrections: 0 applied, 0 not applied, 0 disputed" in lines_of(out)


def test_cell_correction_source_now_agrees(tmp_path, monkeypatch, capsys):
    w, duckdb_path, template = make_workspace(
        tmp_path, monkeypatch, "contract_id,value\nALD-1,1000\n"
    )
    create_forecast_table(template)
    create_correction_table(template)
    append_records(w, [record("corrected", "2026-12-26T10:00:00Z")])

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0, out
    rows = correction_rows(duckdb_path)
    assert len(rows) == 1
    assert rows[0][0] == "x1"
    assert rows[0][1] == "not_applied"
    assert rows[0][2] == "source_now_agrees"
    assert "  x1 sources/forecast.csv: source_now_agrees" in lines_of(out)
    assert forecast_value(duckdb_path) == "1000"


def test_cell_correction_source_now_states(tmp_path, monkeypatch, capsys):
    w, duckdb_path, template = make_workspace(
        tmp_path, monkeypatch, "contract_id,value\nALD-1,12000\n"
    )
    create_forecast_table(template)
    create_correction_table(template)
    append_records(w, [record("corrected", "2026-12-26T10:00:00Z")])

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out
    assert code == 0, out
    rows = correction_rows(duckdb_path)
    assert len(rows) == 1
    assert rows[0][0] == "x1"
    assert rows[0][1] == "not_applied"
    assert rows[0][2] == "source_now_states 12000"
    assert "  x1 sources/forecast.csv: source_now_states 12000" in lines_of(out)
    assert forecast_value(duckdb_path) == "12000"