# hotdocs-criterion: sha256:173a4b48acd85fa7c85c63e943160a8c55d9e00ac856a1fd4c69f945f104bc94
import json
import os
import stat
import sys

import duckdb

import build_task


def _make_template(tmp_path, ddl):
    template = tmp_path / "template.duckdb"
    for p in (template, tmp_path / "template.duckdb.wal"):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
    finally:
        con.close()
    return template


def _make_fake_dmt(tmp_path):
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
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _profile_path(w):
    text = (w / "model" / "profiles.yml").read_text(encoding="utf-8")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            v = s[len("path:"):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            return v
    return None


def _rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    csv_path = w / "sources" / "t.csv"
    csv_path.write_text("id,x\n1,a\n", encoding="utf-8")

    _make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    script = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    named = _profile_path(w)
    assert named is not None
    assert os.path.realpath(named) == os.path.realpath(duckdb_path)

    csv_path.write_text("id,x,extra\n1,a,q\n", encoding="utf-8")
    _make_template(
        tmp_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")