# hotdocs-criterion: sha256:3697c3af3ed2b482ee7ef252b4af51e7aff7f0c99e2887845aba75d5a0d8da45
import os
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[len('path:'):].strip()",
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in (\"'\", '\"'):",
        "                    path = path[1:-1]",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path, template


def make_template(template, ddl):
    if template.exists():
        template.unlink()
    wal = str(template) + ".wal"
    if os.path.exists(wal):
        os.remove(wal)
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def read_rows(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def profile_path(profiles_file):
    found = None
    for line in profiles_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("path:"):
            value = s[len("path:"):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            found = value
    return found


def test_ac_build_014_shape_change_builds_into_fresh_database(tmp_path, monkeypatch):
    script, log_path, template = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_path = w / "sources" / "t.csv"
    csv_path.write_text("id,x\n1,a\n", encoding="utf-8")

    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(str(duckdb_path) + ".next")

    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    named = profile_path(profiles)
    assert named is not None
    assert named == str(duckdb_path) or os.path.realpath(named) == os.path.realpath(str(duckdb_path))

    csv_path.write_text("id,x,extra\n1,a,q\n", encoding="utf-8")
    make_template(
        template,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(str(duckdb_path) + ".next")