# hotdocs-criterion: sha256:4d39ac6e59b5277f700230d57c20769bf79d22453156894cc169158ec3901705
import os
import stat
import sys

import duckdb

import build_task


OBJECTS = "main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)"


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def _make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    finally:
        con.close()


def _make_workspace(tmp_path, duckdb_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path).replace("'", "\"") + "\n"
    )
    # repr of a plain path string gives a single-quoted literal; use a TOML literal string instead
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + duckdb_path + "'\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def _write_csv(w, text):
    with open(os.path.join(str(w), "sources", "t.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _rows_t(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute("SELECT id, x FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()


def test_ac_build_017_other_objects_stop_build_and_replace_drops_them(tmp_path, monkeypatch, capsys):
    duckdb_path = str(tmp_path / "factpull.duckdb")
    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)
    _make_template(tmp_path)
    w = _make_workspace(tmp_path, duckdb_path)
    _write_csv(w, "id,x\n1,a\n")

    # First build
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 0

    build_json_path = os.path.join(str(w), ".factpull", "build.json")
    with open(build_json_path, "rb") as f:
        build_json_before = f.read()

    # The test creates objects Factpull did not create
    con = duckdb.connect(duckdb_path)
    try:
        con.execute("CREATE TABLE main.notes (n VARCHAR)")
        con.execute("INSERT INTO main.notes VALUES ('mine')")
        con.execute("CREATE VIEW main.t_view AS select * from main.t")
        con.execute("CREATE SCHEMA scratch")
        con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    finally:
        con.close()

    _write_csv(w, "id,x\n1,a\n2,b\n")

    # Second build: stops with exit 3
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    expected_err = (
        "factpull: " + duckdb_path + " holds objects Factpull did not create: " + OBJECTS + "\n"
        + "factpull: keep your own tables and views in a separate database file that attaches this one read-only, "
        + "ATTACH '" + duckdb_path + "' AS factpull (READ_ONLY), or run factpull build --replace to drop them\n"
    )
    assert err == expected_err

    with open(log_path, encoding="utf-8") as f:
        log_lines = [line.strip() for line in f if line.strip()]
    assert log_lines == ["compile", "plan", "apply", "test"]

    assert _rows_t(duckdb_path) == [(1, "a")]
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        assert con.execute("SELECT n FROM main.notes").fetchall() == [("mine",)]
    finally:
        con.close()
    assert not os.path.exists(duckdb_path + ".next")
    with open(build_json_path, "rb") as f:
        assert f.read() == build_json_before

    # Third build with --replace
    capsys.readouterr()
    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    lines = out.splitlines()
    assert lines, out
    assert lines[0] == "Replacing 4 object(s) Factpull did not create: " + OBJECTS

    assert _rows_t(duckdb_path) == [(1, "a"), (2, "b")]
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]
        notes = con.execute(
            "SELECT count(*) FROM duckdb_tables() WHERE database_name = ? "
            "AND schema_name = 'main' AND table_name = 'notes'",
            [db],
        ).fetchone()[0]
        views = con.execute(
            "SELECT count(*) FROM duckdb_views() WHERE database_name = ? "
            "AND schema_name = 'main' AND view_name = 't_view'",
            [db],
        ).fetchone()[0]
        schemas = con.execute(
            "SELECT count(*) FROM duckdb_schemas() WHERE database_name = ? "
            "AND schema_name = 'scratch'",
            [db],
        ).fetchone()[0]
    finally:
        con.close()
    assert notes == 0
    assert views == 0
    assert schemas == 0

    # Fourth build: nothing to replace
    _write_csv(w, "id,x\n1,a\n2,b\n3,c\n")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert not any(line.startswith("Replacing") for line in out.splitlines())