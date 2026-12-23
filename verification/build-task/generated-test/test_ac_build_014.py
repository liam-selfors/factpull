# hotdocs-criterion: sha256:749078f6450257537693b62f0892dd29dfad29b3a254643936890234689269f0
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE):\n"
        "        dest = profile_path()\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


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


def _rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def _profile_paths(profiles_path):
    paths = []
    with open(profiles_path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[len("path:"):].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                    v = v[1:-1]
                paths.append(v)
    return paths


def test_ac_build_014_rebuild_into_next_database_with_changed_schema(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
        encoding="utf-8",
    )
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    _make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    assert _profile_paths(str(profiles)) == [duckdb_path]

    csv_path.write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        tmp_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert _rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")