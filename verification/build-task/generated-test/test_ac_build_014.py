# hotdocs-criterion: sha256:66409c944abc9f21dfab62c949c5d87ec637827d74d19ff37f42bc105f95767d
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _profile_path(profiles_text):
    for line in profiles_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("path:"):
            value = stripped[len("path:"):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value
    return None


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh.read().splitlines():\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def _make_template(tmp_path, ddl):
    template = tmp_path / "template.duckdb"
    for p in (str(template), str(template) + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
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


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "t.csv").write_bytes(b"id,x\n1,a\n")

    dmt, _log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    _make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    code = build_task.main(["build", "--workspace", str(w)])
    assert code == 0
    assert _read_rows(duckdb_path, "id, x") == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")

    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    assert _profile_path(profiles.read_text(encoding="utf-8")) == duckdb_path

    # Second build: changed source and changed template.
    (w / "sources" / "t.csv").write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        tmp_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    code = build_task.main(["build", "--workspace", str(w)])
    assert code == 0
    assert _read_rows(duckdb_path, "id, x, extra") == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")