# hotdocs-criterion: sha256:d172f5d27d0cdbd8aa7f8d9144460ebd5f82f2554df5f95757b299cda282fc5e
import json
import os
import stat
import sys

import duckdb

import build_task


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
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _rows(db_path, sql):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    db_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(db_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    # First build
    rc = build_task.main(["build", "--workspace", str(w)])
    out1 = capsys.readouterr()
    assert rc == 0, out1.err

    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()

    # The test creates its own objects in the database
    con = duckdb.connect(db_path)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    # Second build: refused
    rc = build_task.main(["build", "--workspace", str(w)])
    out2 = capsys.readouterr()
    assert rc == 3
    assert out2.out == ""
    expected_err = (
        "factpull: " + db_path + " holds objects Factpull did not create: "
        "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)\n"
        "factpull: keep your own tables and views in a separate database file that attaches "
        "this one read-only, ATTACH '" + db_path + "' AS factpull (READ_ONLY), "
        "or run factpull build --replace to drop them\n"
    )
    assert out2.err == expected_err

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]

    assert _rows(db_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a")]
    assert _rows(db_path, "SELECT n FROM main.notes") == [("mine",)]
    assert not os.path.exists(db_path + ".next")
    assert build_json.read_bytes() == first_build_json

    # Third build: --replace
    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out3 = capsys.readouterr()
    assert rc == 0, out3.err
    lines3 = out3.out.splitlines()
    assert lines3, out3.out
    assert lines3[0] == (
        "Replacing 4 object(s) Factpull did not create: main.notes (table), "
        "main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    )
    assert _rows(db_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a"), (2, "b")]
    assert _rows(
        db_path,
        "SELECT count(*) FROM duckdb_tables() WHERE database_name = current_database() "
        "AND schema_name = 'main' AND table_name = 'notes'",
    ) == [(0,)]
    assert _rows(
        db_path,
        "SELECT count(*) FROM duckdb_views() WHERE database_name = current_database() "
        "AND schema_name = 'main' AND view_name = 't_view'",
    ) == [(0,)]
    assert _rows(
        db_path,
        "SELECT count(*) FROM duckdb_schemas() WHERE database_name = current_database() "
        "AND schema_name = 'scratch'",
    ) == [(0,)]

    # Fourth build: nothing to replace
    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    rc = build_task.main(["build", "--workspace", str(w)])
    out4 = capsys.readouterr()
    assert rc == 0, out4.err
    assert not any(line.startswith("Replacing") for line in out4.out.splitlines())