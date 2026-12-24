# hotdocs-criterion: sha256:26fb3f62ce6b6f0b12c1f0936f761039efc63d9d02272241909cacfef24a29de
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _yaml_scalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return v[1:-1]
    return v


def _profile_path(profiles_file):
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                return _yaml_scalar(s[len("path:"):])
    return None


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "def scalar(v):\n"
        "    v = v.strip()\n"
        "    if len(v) >= 2 and v[0] == v[-1] == \"'\":\n"
        "        return v[1:-1].replace(\"''\", \"'\")\n"
        "    if len(v) >= 2 and v[0] == v[-1] == '\"':\n"
        "        return v[1:-1]\n"
        "    return v\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                return scalar(s[len('path:'):])\n"
        "    return None\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(template_path, ddl):
    if os.path.exists(template_path):
        os.remove(template_path)
    if os.path.exists(str(template_path) + ".wal"):
        os.remove(str(template_path) + ".wal")
    con = duckdb.connect(str(template_path))
    try:
        con.execute(ddl)
    finally:
        con.close()


def _rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n",
        encoding="utf-8",
    )
    (sources / "t.csv").write_bytes(b"id,x\n1,a\n")

    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    _make_template(template_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    assert _profile_path(str(profiles)) == duckdb_path

    # Second build: source gains a column, template gains a NOT NULL column.
    (sources / "t.csv").write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        template_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")