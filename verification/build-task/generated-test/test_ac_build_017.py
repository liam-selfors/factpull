# hotdocs-criterion: sha256:1adf06b4a6075029680d0a9493b9e6990aa834363f26baf9276a079e94f691d7
import os
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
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
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _rows(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _count(db_path, sql):
    return _rows(db_path, sql)[0][0]


def test_ac_build_017_other_objects_stop_and_replace(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "db.duckdb")
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = 'none'\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n",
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

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)

    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()

    con = duckdb.connect(duckdb_path)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == (
        "factpull: " + duckdb_path + " holds objects Factpull did not create: "
        "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)\n"
        "factpull: keep your own tables and views in a separate database file that attaches "
        "this one read-only, ATTACH '" + duckdb_path + "' AS factpull (READ_ONLY), "
        "or run factpull build --replace to drop them\n"
    )
    log_lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert log_lines == ["compile", "plan", "apply", "test"]
    assert _rows(duckdb_path, "select id, x from main.t order by id") == [(1, "a")]
    assert _rows(duckdb_path, "select n from main.notes") == [("mine",)]
    assert not os.path.exists(duckdb_path + ".next")
    assert build_json.read_bytes() == first_build_json

    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert out.splitlines()[0] == (
        "Replacing 4 object(s) Factpull did not create: main.notes (table), "
        "main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    )
    assert _rows(duckdb_path, "select id, x from main.t order by id") == [(1, "a"), (2, "b")]
    assert _count(
        duckdb_path,
        "select count(*) from duckdb_tables() where database_name = current_database() "
        "and schema_name = 'main' and table_name = 'notes'",
    ) == 0
    assert _count(
        duckdb_path,
        "select count(*) from duckdb_views() where database_name = current_database() "
        "and schema_name = 'main' and view_name = 't_view'",
    ) == 0
    assert _count(
        duckdb_path,
        "select count(*) from duckdb_schemas() where database_name = current_database() "
        "and schema_name = 'scratch'",
    ) == 0

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert not any(line.startswith("Replacing") for line in out.splitlines())