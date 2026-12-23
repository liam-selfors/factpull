# hotdocs-criterion: sha256:fcb0e1ab18323ee5839d43b7f84fea9dc582e27991cd9e82e08481c7c2babfe4
"""AC-BUILD-017: a DuckDB file holding objects Factpull did not create stops
the build (exit 3, nothing changed); --replace replaces them."""

import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in " + repr("'\"") + ":",
        "                    v = v[1:-1]",
        "                path = v",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _query(db_path, sql):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_ac_build_017(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    (w / "factpull.toml").write_text(
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n",
        encoding="utf-8",
    )
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    con.execute("CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    # First build.
    assert build_task.main(["build", "--workspace", str(w)]) == 0
    capsys.readouterr()
    build_json = w / ".factpull" / "build.json"
    first_build_json = build_json.read_bytes()
    first_log = log_path.read_text(encoding="utf-8")

    # The user's own objects.
    con = duckdb.connect(duckdb_path)
    con.execute("CREATE TABLE main.notes (n VARCHAR)")
    con.execute("INSERT INTO main.notes VALUES ('mine')")
    con.execute("CREATE VIEW main.t_view AS select * from main.t")
    con.execute("CREATE SCHEMA scratch")
    con.execute("CREATE TABLE scratch.dmt_x (n INTEGER)")
    con.close()

    csv_path.write_bytes(b"id,x\n1,a\n2,b\n")

    # Second build: refused.
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 3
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
    assert log_path.read_text(encoding="utf-8") == first_log
    assert _query(duckdb_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a")]
    assert _query(duckdb_path, "SELECT n FROM main.notes") == [("mine",)]
    assert not os.path.exists(duckdb_path + ".next")
    assert build_json.read_bytes() == first_build_json

    # Third build with --replace.
    rc = build_task.main(["build", "--replace", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert out.splitlines()[0] == (
        "Replacing 4 object(s) Factpull did not create: " + objects
    )
    assert _query(duckdb_path, "SELECT id, x FROM main.t ORDER BY id") == [(1, "a"), (2, "b")]
    assert _query(
        duckdb_path,
        "SELECT table_name FROM duckdb_tables() WHERE schema_name = 'main' AND table_name = 'notes'",
    ) == []
    assert _query(
        duckdb_path,
        "SELECT view_name FROM duckdb_views() WHERE schema_name = 'main' AND view_name = 't_view'",
    ) == []
    assert _query(
        duckdb_path,
        "SELECT schema_name FROM duckdb_schemas() WHERE schema_name = 'scratch'",
    ) == []

    # Fourth build: nothing to replace.
    csv_path.write_bytes(b"id,x\n1,a\n2,b\n3,c\n")
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert rc == 0, err
    assert not any(line.startswith("Replacing") for line in out.splitlines())