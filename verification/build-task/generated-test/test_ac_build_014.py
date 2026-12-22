# hotdocs-criterion: sha256:541bf45a8cb653d74757dd4f113c97a2c1da25be47cad7e15e36bb91829a1169
import os
import stat
import sys

import duckdb

import build_task


def _write_template(path, create_sql):
    for p in (path, path + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(path)
    try:
        con.execute(create_sql)
    finally:
        con.close()


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script_path = str(tmp_path / "fake_dmt")
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "args = sys.argv[1:]\n"
        "cmd = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(source)
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, template_path


def _read_rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def _profile_path_value(profiles_path):
    with open(profiles_path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[len("path:"):].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                return v
    return None


def test_ac_build_014_next_database_swap_with_changed_columns(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")

    toml_text = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    dmt_path, template_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    _write_template(template_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    # First build
    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")

    profiles_path = str(w / "model" / "profiles.yml")
    assert os.path.isfile(profiles_path)
    assert _profile_path_value(profiles_path) == duckdb_path

    # Second build with a changed source and a template with a NOT NULL column
    csv_path.write_bytes(b"id,x,extra\n1,a,q\n")
    _write_template(
        template_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")