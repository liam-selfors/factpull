# hotdocs-criterion: sha256:d3e6ddb50af9f6e138b1e61646a496e0735b138cf6773e3e32cdd34d8c82daf3
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip().strip(\"'\\\"\")\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _rows(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _names(db_path):
    con = duckdb.connect(db_path, read_only=True)
    try:
        tables = con.execute(
            "select schema_name, table_name from duckdb_tables() where not internal"
        ).fetchall()
        views = con.execute(
            "select schema_name, view_name from duckdb_views() where not internal"
        ).fetchall()
        schemas = con.execute(
            "select schema_name from duckdb_schemas() where not internal"
        ).fetchall()
        return set(tables), set(views), set(s[0] for s in schemas)
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(db) + "\n",
        encoding="utf-8",
    )
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # First build
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()

    # Objects Factpull did not create
    con = duckdb.connect(db)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    # Second build: refused
    log_before = log_path.read_text(encoding="utf-8").splitlines()
    assert log_before == ["compile", "plan", "apply", "test"]
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 3, (out, err)
    assert out == ""
    expected_err = (
        "factpull: " + db + " holds objects Factpull did not create: "
        "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)\n"
        "factpull: keep your own tables and views in a separate database file that attaches "
        "this one read-only, ATTACH '" + db + "' AS factpull (READ_ONLY), or run factpull "
        "build --replace to drop them\n"
    )
    assert err == expected_err
    assert log_path.read_text(encoding="utf-8").splitlines() == ["compile", "plan", "apply", "test"]
    assert _rows(db, "select id, x from main.t order by id") == [(1, "a")]
    assert _rows(db, "select n from main.notes") == [("mine",)]
    assert not os.path.exists(db + ".next")
    assert build_json.read_bytes() == first_build_json

    # Third build: --replace
    capsys.readouterr()
    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    lines = out.splitlines()
    assert lines, (out, err)
    assert lines[0] == (
        "Replacing 4 object(s) Factpull did not create: main.notes (table), "
        "main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    )
    assert _rows(db, "select id, x from main.t order by id") == [(1, "a"), (2, "b")]
    tables, views, schemas = _names(db)
    assert ("main", "notes") not in tables
    assert ("main", "t_view") not in views
    assert "scratch" not in schemas

    # Fourth build: nothing to replace
    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert not any(line.startswith("Replacing") for line in out.splitlines())