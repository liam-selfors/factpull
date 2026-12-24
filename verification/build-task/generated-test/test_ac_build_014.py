# hotdocs-criterion: sha256:e33b09f885998c4a765e3c48c54339a7b370bfc6c143c87e9852a078d5bca13c
import json
import os
import stat
import sys

import duckdb

import build_task


def make_template(tmp_path, create_sql):
    template = tmp_path / "template.duckdb"
    for p in (template, tmp_path / "template.duckdb.wal"):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(create_sql)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return template


def make_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[5:].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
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
    return script, log


def read_rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()


def profile_paths(profiles_file):
    paths = []
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[5:].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                paths.append(v)
    return paths


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
        encoding="utf-8",
    )
    csv = sources / "t.csv"
    csv.write_bytes(b"id,x\n1,a\n")

    script, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")

    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    paths = profile_paths(str(profiles))
    assert paths, "profiles.yml names no path"
    assert any(
        p == duckdb_path or os.path.realpath(p) == os.path.realpath(duckdb_path)
        for p in paths
    ), paths
    assert all(not p.endswith(".next") for p in paths), paths

    # Second build: changed source and template with an extra NOT NULL column.
    csv.write_bytes(b"id,x,extra\n1,a,q\n")
    make_template(
        tmp_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")