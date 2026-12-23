# hotdocs-criterion: sha256:4a289a9d628d668dd21290d0774191bffd606c5e870a430c248cfedcec14153d
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_DMT_BODY = (
    "import json, os, shutil, sys\n"
    "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(os.path.join(TMP, 'dmt.log'), 'a') as f:\n"
    "    f.write(cmd + '\\n')\n"
    "if cmd == 'apply':\n"
    "    tpl = os.path.join(TMP, 'template.duckdb')\n"
    "    if os.path.exists(tpl):\n"
    "        target = None\n"
    "        with open('profiles.yml', encoding='utf-8') as f:\n"
    "            for line in f:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    v = s[len('path:'):].strip()\n"
    "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
    "                        v = v[1:-1]\n"
    "                    target = v\n"
    "        if target:\n"
    "            shutil.copyfile(tpl, target)\n"
    "fail_path = os.path.join(TMP, 'dmt_fail.json')\n"
    "if os.path.exists(fail_path):\n"
    "    with open(fail_path, encoding='utf-8') as f:\n"
    "        spec = json.load(f)\n"
    "    if spec['cmd'] == cmd:\n"
    "        if spec.get('stderr'):\n"
    "            sys.stderr.write(spec['stderr'] + '\\n')\n"
    "            sys.stderr.flush()\n"
    "        sys.exit(spec['code'])\n"
    "if cmd == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def make_fake_dmt(tmp_path):
    path = tmp_path / "fake_dmt"
    source = "#!" + sys.executable + "\n" + "TMP = " + repr(str(tmp_path)) + "\n" + FAKE_DMT_BODY
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path)


def set_failure(tmp_path, cmd, code, stderr_text=""):
    (tmp_path / "dmt_fail.json").write_text(
        json.dumps({"cmd": cmd, "code": code, "stderr": stderr_text}), encoding="utf-8"
    )


def clear_failure(tmp_path):
    p = tmp_path / "dmt_fail.json"
    if p.exists():
        p.unlink()


def make_template(tmp_path, create_sql):
    tpl = tmp_path / "template.duckdb"
    for p in (tpl, tmp_path / "template.duckdb.wal"):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(tpl))
    try:
        con.execute(create_sql)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def make_workspace(root, duckdb_path, csv_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / "src").mkdir(exist_ok=True)
    toml = (
        "[sources]\n"
        + "paths = [" + json.dumps("src") + "]\n"
        + "\n[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")
    (root / "src" / "t.csv").write_text(csv_text, encoding="utf-8")
    return str(root)


def snapshot_model(model_dir):
    result = {}
    for dirpath, _dirnames, filenames in os.walk(model_dir):
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, model_dir)
            with open(full, "rb") as f:
                result[rel] = f.read()
    return result


def profiles_path_value(model_dir):
    with open(os.path.join(model_dir, "profiles.yml"), encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[len("path:"):].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                return v
    return None


def dirs_in(path):
    return {name for name in os.listdir(path) if os.path.isdir(os.path.join(path, name))}


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    duckdb_path = tmp_path / "f.duckdb"
    w_root = tmp_path / "w"
    w = make_workspace(w_root, duckdb_path, "id,x\n1,a\n")
    model_dir = os.path.join(w, "model")

    # First build
    clear_failure(tmp_path)
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # Second build
    (w_root / "src" / "t.csv").write_text("id,x,extra\n1,a,q\n", encoding="utf-8")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    after_second = snapshot_model(model_dir)
    assert after_second
    parent_dirs_before = dirs_in(os.path.dirname(model_dir))

    # Third build: apply fails
    (w_root / "src" / "t.csv").write_text("id,x,extra\n1,a,q\n2,b,r\n", encoding="utf-8")
    set_failure(tmp_path, "apply", 1, "NOT NULL constraint failed: t.extra")
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()
    assert [tuple(r) for r in rows] == [(1, "a", "q")]

    assert not os.path.exists(str(duckdb_path) + ".next")

    named = profiles_path_value(model_dir)
    assert named is not None
    assert os.path.realpath(named) == os.path.realpath(str(duckdb_path))

    after_third = snapshot_model(model_dir)
    assert set(after_third) == set(after_second), "files under model were added or removed"
    for rel, data in after_second.items():
        assert after_third[rel] == data, rel

    parent_dirs_after = dirs_in(os.path.dirname(model_dir))
    assert parent_dirs_after - parent_dirs_before == set()

    # Fourth build: compile fails
    (w_root / "src" / "t.csv").write_text("id,x,extra,city\n1,a,q,Oslo\n", encoding="utf-8")
    set_failure(tmp_path, "compile", 1)
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err

    after_fourth = snapshot_model(model_dir)
    for rel, data in after_second.items():
        assert rel in after_fourth, rel
        assert after_fourth[rel] == data, rel
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Fresh workspace w2 without a model folder, compile fails
    w2_root = tmp_path / "w2"
    w2 = make_workspace(w2_root, tmp_path / "f2.duckdb", "id\n1\n")
    assert not os.path.exists(os.path.join(w2, "model"))
    set_failure(tmp_path, "compile", 1)
    rc = build_task.main(["build", "--workspace", w2])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    assert not os.path.exists(os.path.join(w2, "model"))