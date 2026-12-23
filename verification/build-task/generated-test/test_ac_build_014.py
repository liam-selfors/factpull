# hotdocs-criterion: sha256:8e1606d8bb4f9713122db9997c343ba2d7750027ed9a28476637fb255cd42911
import json
import os
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def make_template(tmp_path, ddl):
    template = tmp_path / "template.duckdb"
    if template.exists():
        template.unlink()
    wal = tmp_path / "template.duckdb.wal"
    if wal.exists():
        wal.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
    finally:
        con.close()


def read_rows(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()


def profile_path_value(profiles_text):
    for line in profiles_text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            v = s[len("path:"):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
                v = v[1:-1]
            return v
    return None


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "t.csv").write_bytes(b"id,x\n1,a\n")

    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    next_path = str(duckdb_path) + ".next"

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(next_path)
    profiles = (w / "model" / "profiles.yml").read_text(encoding="utf-8")
    assert profile_path_value(profiles) == str(duckdb_path)

    (sources / "t.csv").write_bytes(b"id,x,extra\n1,a,q\n")
    make_template(
        tmp_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(next_path)