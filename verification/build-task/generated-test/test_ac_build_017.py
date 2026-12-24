# hotdocs-criterion: sha256:465246eac63ba3ca0ab166b41c8142876a1bd4ed3451a9fa87039c0a9b70457d
import json
import os
import stat
import sys

import duckdb

import build_task


def write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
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
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(db) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "t.csv").write_text("id,x\n1,a\n", encoding="utf-8")
    return w, db


def make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    finally:
        con.close()


def rows_of(db, sql):
    con = duckdb.connect(db, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    dmt, log_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w, db = make_workspace(tmp_path)
    make_template(tmp_path)

    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 0

    con = duckdb.connect(db)
    try:
        con.execute("CREATE TABLE main.notes (n VARCHAR)")
        con.execute("INSERT INTO main.notes VALUES ('mine')")
        con.execute("CREATE VIEW main.t_view AS select * from main.t")
        con.execute("CREATE SCHEMA scratch")
        con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    finally:
        con.close()

    build_json = w / ".factpull" / "build.json"
    before = build_json.read_bytes()

    (w / "sources" / "t.csv").write_text("id,x\n1,a\n2,b\n", encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    expected_err = (
        "factpull: " + db + " holds objects Factpull did not create: "
        "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)\n"
        "factpull: keep your own tables and views in a separate database file that attaches "
        "this one read-only, ATTACH '" + db + "' AS factpull (READ_ONLY), or run factpull "
        "build --replace to drop them\n"
    )
    assert err == expected_err
    with open(log_path, encoding="utf-8") as f:
        log = [line for line in f.read().splitlines() if line]
    assert log == ["compile", "plan", "apply", "test"]
    assert sorted(rows_of(db, "SELECT id, x FROM main.t")) == [(1, "a")]
    assert rows_of(db, "SELECT n FROM main.notes") == [("mine",)]
    assert not os.path.exists(db + ".next")
    assert build_json.read_bytes() == before

    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out.splitlines()[0] == (
        "Replacing 4 object(s) Factpull did not create: main.notes (table), "
        "main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    )
    assert sorted(rows_of(db, "SELECT id, x FROM main.t")) == [(1, "a"), (2, "b")]
    assert rows_of(
        db,
        "SELECT table_name FROM duckdb_tables() WHERE schema_name = 'main' AND table_name = 'notes'",
    ) == []
    assert rows_of(
        db,
        "SELECT view_name FROM duckdb_views() WHERE schema_name = 'main' AND view_name = 't_view'",
    ) == []
    assert rows_of(
        db,
        "SELECT schema_name FROM duckdb_schemas() WHERE schema_name = 'scratch'",
    ) == []

    (w / "sources" / "t.csv").write_text("id,x\n1,a\n2,b\n3,c\n", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert not any(line.startswith("Replacing") for line in out.splitlines())