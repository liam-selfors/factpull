# hotdocs-criterion: sha256:5e4b075dfdeda855a7d7d34d166811b7dd8a05802e4954fcc4b43d9ee754360c
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def write_fake_dmt(tmp_path, log_path, template_path):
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
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] == \"'\":\n"
        "                    v = v[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(v) >= 2 and v[0] == v[-1] and v[0] == '\"':\n"
        "                    v = v[1:-1]\n"
        "                path = v\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_rows(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    con.close()

    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    root = tool_root()

    # First build
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=root)
    capsys.readouterr()
    assert rc == 0
    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()

    # User's own objects
    con = duckdb.connect(duckdb_path)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    # Second build: refused
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=root)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    objects = "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    expected_err = (
        "factpull: " + duckdb_path + " holds objects Factpull did not create: " + objects + "\n"
        "factpull: keep your own tables and views in a separate database file that attaches this one "
        "read-only, ATTACH '" + duckdb_path + "' AS factpull (READ_ONLY), or run factpull build "
        "--replace to drop them\n"
    )
    assert err == expected_err
    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]
    assert read_rows(duckdb_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a")]
    assert read_rows(duckdb_path, "SELECT n FROM main.notes") == [("mine",)]
    assert not os.path.exists(duckdb_path + ".next")
    assert build_json.read_bytes() == first_build_json

    # Third build: --replace
    rc = build_task.main(["build", "--replace", "--workspace", str(w)], repo_root=root)
    out, err = capsys.readouterr()
    assert rc == 0, err
    lines = out.splitlines()
    assert lines, out
    assert lines[0] == "Replacing 4 object(s) Factpull did not create: " + objects
    assert read_rows(duckdb_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a"), (2, "b")]
    assert read_rows(
        duckdb_path,
        "SELECT count(*) FROM duckdb_tables() WHERE schema_name = 'main' AND table_name = 'notes'",
    ) == [(0,)]
    assert read_rows(
        duckdb_path,
        "SELECT count(*) FROM duckdb_views() WHERE schema_name = 'main' AND view_name = 't_view'",
    ) == [(0,)]
    assert read_rows(
        duckdb_path,
        "SELECT count(*) FROM duckdb_schemas() WHERE schema_name = 'scratch'",
    ) == [(0,)]

    # Fourth build: nothing foreign left
    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=root)
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert not any(line.startswith("Replacing") for line in out.splitlines())