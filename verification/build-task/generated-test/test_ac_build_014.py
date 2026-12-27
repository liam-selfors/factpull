# hotdocs-criterion: sha256:3d18d571dae802dfb2bee81e72303ac0fc9afed737ab5baa495e4c1fc59bffb5
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def unquote(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1]
    return text


def profile_path(profiles_file):
    found = None
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                found = unquote(s[len("path:"):])
    return found


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(template_path)) + "\n"
    src += "def unquote(text):\n"
    src += "    text = text.strip()\n"
    src += "    if len(text) >= 2 and text[0] == \"'\" and text[-1] == \"'\":\n"
    src += "        return text[1:-1].replace(\"''\", \"'\")\n"
    src += "    if len(text) >= 2 and text[0] == '\"' and text[-1] == '\"':\n"
    src += "        return text[1:-1]\n"
    src += "    return text\n"
    src += "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a', encoding='utf-8') as f:\n"
    src += "    f.write(cmd + '\\n')\n"
    src += "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    path = None\n"
    src += "    with open('profiles.yml', encoding='utf-8') as f:\n"
    src += "        for line in f:\n"
    src += "            s = line.strip()\n"
    src += "            if s.startswith('path:'):\n"
    src += "                path = unquote(s[len('path:'):])\n"
    src += "    if path:\n"
    src += "        shutil.copyfile(TEMPLATE, path)\n"
    src += "if cmd == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_template(template_path, ddl):
    if os.path.exists(template_path):
        os.remove(template_path)
    if os.path.exists(str(template_path) + ".wal"):
        os.remove(str(template_path) + ".wal")
    con = duckdb.connect(str(template_path))
    try:
        con.execute(ddl)
    finally:
        con.close()


def read_rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def same_path(a, b):
    if a == b:
        return True
    return os.path.realpath(a) == os.path.realpath(b)


def test_ac_build_014(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = ""
    toml += "[sources]\n"
    toml += "paths = [\"sources\"]\n"
    toml += "\n"
    toml += "[model]\n"
    toml += "provider = \"none\"\n"
    toml += "\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id,x\n1,a\n")

    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    make_template(template_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    dmt = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # First build
    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    profiles = w / "model" / "profiles.yml"
    assert profiles.is_file()
    named = profile_path(str(profiles))
    assert named is not None
    assert same_path(named, duckdb_path)

    # Second build with a changed source and template
    csv_path.write_bytes(b"id,x,extra\n1,a,q\n")
    make_template(
        template_path,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )
    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")