# hotdocs-criterion: sha256:b25c23fec55a39d4813ecf5cab3bb78b6c0cdc02239b6dd0e9130b68b15c562c
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    control = str(tmp_path / "control")
    os.makedirs(control, exist_ok=True)
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "CONTROL = " + repr(control) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "def profile_path():\n"
        "    if not os.path.exists('profiles.yml'):\n"
        "        return None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[5:].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    p = profile_path()\n"
        "    if p:\n"
        "        shutil.copyfile(TEMPLATE, p)\n"
        "fail = os.path.join(CONTROL, 'fail_' + cmd)\n"
        "if os.path.exists(fail):\n"
        "    with open(fail, encoding='utf-8') as f:\n"
        "        msg = f.read()\n"
        "    if msg:\n"
        "        sys.stderr.write(msg + '\\n')\n"
        "        sys.stderr.flush()\n"
        "    sys.exit(1)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, control


def set_fail(control, cmd, message):
    with open(os.path.join(control, "fail_" + cmd), "w", encoding="utf-8") as f:
        f.write(message)


def clear_fail(control):
    for name in os.listdir(control):
        os.remove(os.path.join(control, name))


def make_template(tmp_path, create_sql):
    template = tmp_path / "template.duckdb"
    for p in (template, tmp_path / "template.duckdb.wal"):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(create_sql)
    finally:
        con.close()


def make_workspace(ws, duckdb_path):
    os.makedirs(os.path.join(str(ws), "sources"), exist_ok=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    with open(os.path.join(str(ws), "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(toml)


def write_csv(ws, text):
    with open(os.path.join(str(ws), "sources", "t.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def snapshot_files(folder):
    out = {}
    for root, _dirs, files in os.walk(folder):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder)
            with open(full, "rb") as f:
                out[rel] = f.read()
    return out


def dirs_in(folder):
    return {n for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))}


def profile_path(model_dir):
    with open(os.path.join(model_dir, "profiles.yml"), encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[5:].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                return v
    return None


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    script, control = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    ws = tmp_path / "w"
    db = tmp_path / "factpull.duckdb"
    make_workspace(ws, db)
    w = str(ws)
    model_dir = os.path.join(w, "model")

    # First build
    write_csv(ws, "id,x\n1,a\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.err

    # Second build
    write_csv(ws, "id,x,extra\n1,a,q\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.err

    after_second = snapshot_files(model_dir)
    assert after_second
    dirs_before = dirs_in(w)

    # Third build: apply fails
    write_csv(ws, "id,x,extra\n1,a,q\n2,b,r\n")
    clear_fail(control)
    set_fail(control, "apply", "NOT NULL constraint failed: t.extra")
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err

    con = duckdb.connect(str(db), read_only=True)
    try:
        rows = con.execute("SELECT id, x, extra FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(str(db) + ".next")
    assert profile_path(model_dir) == str(db)
    assert snapshot_files(model_dir) == after_second
    assert dirs_in(w) - dirs_before == set()

    # Fourth build: compile fails
    write_csv(ws, "id,x,extra,city\n1,a,q,Oslo\n")
    clear_fail(control)
    set_fail(control, "compile", "")
    rc = build_task.main(["build", "--workspace", w])
    capsys.readouterr()
    assert rc == 1
    now = snapshot_files(model_dir)
    assert now == after_second
    for rel, data in now.items():
        assert b"city" not in data, rel

    # Fresh workspace without model folder, compile fails
    ws2 = tmp_path / "w2"
    db2 = tmp_path / "w2.duckdb"
    make_workspace(ws2, db2)
    write_csv(ws2, "id\n1\n")
    assert not os.path.exists(os.path.join(str(ws2), "model"))
    rc = build_task.main(["build", "--workspace", str(ws2)])
    capsys.readouterr()
    assert rc == 1
    assert not os.path.exists(os.path.join(str(ws2), "model"))