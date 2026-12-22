# hotdocs-criterion: sha256:af757e328762776b4dd2448c46d016d24c5bd18918cb02add1c8ef29d0ad783d
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in (\"'\", '\"'):",
        "                    v = v[1:-1]",
        "                path = v",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _rows(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # First build
    assert build_task.main(["build", "--workspace", str(w)]) == 0
    capsys.readouterr()

    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()

    # Test creates its own objects in the database
    con = duckdb.connect(duckdb_path)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    # Second build: refuses
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    objects = "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)"
    expected_err = (
        "factpull: " + duckdb_path + " holds objects Factpull did not create: " + objects + "\n"
        + "factpull: keep your own tables and views in a separate database file that attaches "
        + "this one read-only, ATTACH '" + duckdb_path + "' AS factpull (READ_ONLY), "
        + "or run factpull build --replace to drop them\n"
    )
    assert err == expected_err

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]

    assert _rows(duckdb_path, "select id, x from main.t order by id") == [(1, "a")]
    assert _rows(duckdb_path, "select n from main.notes") == [("mine",)]
    assert not os.path.exists(duckdb_path + ".next")
    assert build_json.read_bytes() == first_build_json

    # Third build with --replace
    code = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0, err
    out_lines = out.splitlines()
    assert out_lines
    assert out_lines[0] == "Replacing 4 object(s) Factpull did not create: " + objects

    assert _rows(duckdb_path, "select id, x from main.t order by id") == [(1, "a"), (2, "b")]
    assert _rows(
        duckdb_path,
        "select count(*) from duckdb_tables() where schema_name = 'main' and table_name = 'notes'",
    ) == [(0,)]
    assert _rows(
        duckdb_path,
        "select count(*) from duckdb_views() where schema_name = 'main' and view_name = 't_view'",
    ) == [(0,)]
    assert _rows(
        duckdb_path,
        "select count(*) from duckdb_schemas() where schema_name = 'scratch'",
    ) == [(0,)]

    # Fourth build: nothing foreign remains
    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 0, err
    assert not any(line.startswith("Replacing") for line in out.splitlines())