# hotdocs-criterion: sha256:0901a51bc2b43603d18e75ef46671ecaea41d48e5a93e0ce82498a3cb8ef1957
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(folder, template):
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "here = " + repr(str(folder)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(os.path.join(here, 'dmt.log'), 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip('\\'\"')\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "fail = os.path.join(here, 'fail_' + cmd)\n"
        "if cmd and os.path.exists(fail):\n"
        "    with open(fail, encoding='utf-8') as f:\n"
        "        msg = f.read()\n"
        "    if msg:\n"
        "        sys.stderr.write(msg + '\\n')\n"
        "    sys.exit(1)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(w, db_path):
    w.mkdir(parents=True, exist_ok=True)
    (w / "sources").mkdir(exist_ok=True)
    toml = (
        "[sources]\n"
        "paths = ['sources']\n"
        "\n"
        "[model]\n"
        "provider = 'none'\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")


def make_template(path, ddl):
    if os.path.exists(path):
        os.remove(path)
    if os.path.exists(str(path) + ".wal"):
        os.remove(str(path) + ".wal")
    con = duckdb.connect(str(path))
    try:
        con.execute(ddl)
    finally:
        con.close()


def snapshot(model_dir):
    out = {}
    for root, _dirs, files in os.walk(model_dir):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, model_dir)
            with open(full, "rb") as f:
                out[rel] = f.read()
    return out


def dirs_in(folder):
    return {e.name for e in os.scandir(folder) if e.is_dir()}


def profiles_path(profiles_file):
    with open(profiles_file, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                return s[len("path:"):].strip().strip("'\"")
    return None


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    template = tmp_path / "template.duckdb"
    w = tmp_path / "w"
    db_path = str(w / "out.duckdb")
    make_workspace(w, db_path)
    csv = w / "sources" / "t.csv"

    dmt_dir = tmp_path / "dmt1"
    dmt = write_fake_dmt(dmt_dir, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # First build.
    csv.write_bytes(b"id,x\n1,a\n")
    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    assert build_task.main(["build", "--workspace", str(w)]) == 0
    capsys.readouterr()

    # Second build.
    csv.write_bytes(b"id,x,extra\n1,a,q\n")
    make_template(
        template,
        "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)",
    )
    assert build_task.main(["build", "--workspace", str(w)]) == 0
    capsys.readouterr()

    model_dir = w / "model"
    after_second = snapshot(str(model_dir))
    assert after_second
    dirs_before = dirs_in(str(w))

    # Third build: apply fails.
    csv.write_bytes(b"id,x,extra\n1,a,q\n2,b,r\n")
    (dmt_dir / "fail_apply").write_text(
        "NOT NULL constraint failed: t.extra", encoding="utf-8"
    )
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in captured.err
    assert "  NOT NULL constraint failed: t.extra" in captured.err

    con = duckdb.connect(db_path, read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(db_path + ".next")
    assert profiles_path(str(model_dir / "profiles.yml")) == db_path
    assert snapshot(str(model_dir)) == after_second
    assert dirs_in(str(w)) <= dirs_before

    # Fourth build: compile fails.
    (dmt_dir / "fail_apply").unlink()
    (dmt_dir / "fail_compile").write_text("", encoding="utf-8")
    csv.write_bytes(b"id,x,extra,city\n1,a,q,Oslo\n")
    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 1
    after_fourth = snapshot(str(model_dir))
    assert after_fourth == after_second
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Fresh workspace without a model folder.
    w2 = tmp_path / "w2"
    db2 = str(w2 / "out.duckdb")
    make_workspace(w2, db2)
    (w2 / "sources" / "t.csv").write_bytes(b"id\n1\n")
    dmt2_dir = tmp_path / "dmt2"
    dmt2 = write_fake_dmt(dmt2_dir, template)
    (dmt2_dir / "fail_compile").write_text("", encoding="utf-8")
    monkeypatch.setenv("FACTPULL_DMT", str(dmt2))
    rc = build_task.main(["build", "--workspace", str(w2)])
    capsys.readouterr()
    assert rc == 1
    assert not os.path.exists(str(w2 / "model"))