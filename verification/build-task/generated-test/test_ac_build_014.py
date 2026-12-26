# hotdocs-criterion: sha256:089b6d87532933e2010edc5c09c958b810bf583228ec8a132ae791b38661e8a1
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _profile_path(profiles_file):
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[len("path:"):].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                return v
    return None


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(str(log_path)) + "\n"
        "template = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    with open(os.path.join(os.getcwd(), 'profiles.yml'), encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(template_path, ddl):
    for p in (str(template_path), str(template_path) + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(str(template_path))
    try:
        con.execute(ddl)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _read_rows(duckdb_path, columns):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute(
            "SELECT " + columns + " FROM main.t ORDER BY id"
        ).fetchall()
    finally:
        con.close()


def test_ac_build_014_builds_into_next_and_swaps(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
        encoding="utf-8",
    )

    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    _make_template(template_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _read_rows(duckdb_path, "id, x") == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    assert _profile_path(str(profiles)) == duckdb_path

    # Second build: source gains a column, template gains a NOT NULL column.
    csv_path.write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        template_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc2 = build_task.main(["build", "--workspace", str(w)])
    assert rc2 == 0
    assert _read_rows(duckdb_path, "id, x, extra") == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")