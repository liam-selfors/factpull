# hotdocs-criterion: sha256:e4963cd5df6971383bdba2a118926f5e5821a019f7a3627521a2028f9bfd9aa9
import os
import stat
import sys

import duckdb

import build_task


def make_template(template_path, ddl):
    for p in (template_path, template_path + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(template_path)
    try:
        con.execute(ddl)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def write_fake_dmt(path, log_path, template_path, fail_flag):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template_path),
        "FAIL = " + repr(fail_flag),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply':",
        "    if os.path.exists(TEMPLATE):",
        "        target = None",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[5:].strip().strip(chr(39)).strip(chr(34))",
        "        if target:",
        "            shutil.copyfile(TEMPLATE, target)",
        "    if os.path.exists(FAIL):",
        "        sys.stderr.write('NOT NULL constraint failed: t.extra\\n')",
        "        sys.stderr.flush()",
        "        sys.exit(1)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def profiles_path_value(profiles_file):
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                return s[5:].strip().strip("'").strip('"')
    return None


def read_rows(db_path):
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()


def test_ac_build_014(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    next_path = duckdb_path + ".next"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    template = str(tmp_path / "template.duckdb")
    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    log_path = str(tmp_path / "dmt.log")
    fail_flag = str(tmp_path / "fail_apply")
    dmt_path = str(tmp_path / "dmt")
    write_fake_dmt(dmt_path, log_path, template, fail_flag)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    profiles_file = str(w / "model" / "profiles.yml")

    # First build
    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(next_path)
    named = profiles_path_value(profiles_file)
    assert named is not None
    assert os.path.realpath(named) == os.path.realpath(duckdb_path)

    # Second build: new non-null column
    csv_path.write_bytes(b"id,x,extra\n1,a,q\n")
    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(next_path)

    # Third build: apply fails
    csv_path.write_bytes(b"id,x,extra\n1,a,q\n2,b,r\n")
    with open(fail_flag, "w", encoding="utf-8") as f:
        f.write("1\n")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in captured.err
    assert "  NOT NULL constraint failed: t.extra" in captured.err
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(next_path)
    named = profiles_path_value(profiles_file)
    assert named is not None
    assert os.path.realpath(named) == os.path.realpath(duckdb_path)