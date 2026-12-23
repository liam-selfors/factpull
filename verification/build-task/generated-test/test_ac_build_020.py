# hotdocs-criterion: sha256:312c9ea65f837be131714836b3e6a76c8732409da8c99b39d91050dc9a012836
import json
import os
import stat
import sys

import duckdb

import build_task


def write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "TMP = " + repr(str(tmp_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(os.path.join(TMP, 'dmt.log'), 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply':",
        "    tpl = os.path.join(TMP, 'template.duckdb')",
        "    if os.path.exists(tpl):",
        "        path = None",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    path = s[5:].strip()",
        "                    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):",
        "                        path = path[1:-1]",
        "        if path:",
        "            shutil.copyfile(tpl, path)",
        "    fail = os.path.join(TMP, 'fail_apply')",
        "    if os.path.exists(fail):",
        "        with open(fail, encoding='utf-8') as f:",
        "            sys.stderr.write(f.read())",
        "        sys.exit(1)",
        "if cmd == 'compile' and os.path.exists(os.path.join(TMP, 'fail_compile')):",
        "    sys.exit(1)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(ws, duckdb_path, csv_text):
    ws.mkdir()
    (ws / "sources").mkdir()
    (ws / "sources" / "t.csv").write_text(csv_text, encoding="utf-8")
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n\n"
        + "[model]\n"
        + "provider = \"none\"\n\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")


def make_template(tmp_path, ddl):
    tpl = tmp_path / "template.duckdb"
    if tpl.exists():
        tpl.unlink()
    wal = tmp_path / "template.duckdb.wal"
    if wal.exists():
        wal.unlink()
    con = duckdb.connect(str(tpl))
    try:
        con.execute(ddl)
    finally:
        con.close()


def snapshot(model_dir):
    result = {}
    for root, _dirs, files in os.walk(model_dir):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, model_dir)
            with open(full, "rb") as f:
                result[rel] = f.read()
    return result


def dirs_in(path):
    return {p.name for p in path.iterdir() if p.is_dir()}


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    dmt = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    w = tmp_path / "w"
    duckdb_path = tmp_path / "out.duckdb"
    make_workspace(w, duckdb_path, "id,x\n1,a\n")

    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    assert build_task.main(["build", "--workspace", str(w)]) == 0

    (w / "sources" / "t.csv").write_text("id,x,extra\n1,a,q\n", encoding="utf-8")
    make_template(
        tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)"
    )
    assert build_task.main(["build", "--workspace", str(w)]) == 0

    model_dir = w / "model"
    after_second = snapshot(str(model_dir))
    parent_dirs_before = dirs_in(model_dir.parent)
    assert after_second

    # Failing apply
    (w / "sources" / "t.csv").write_text("id,x,extra\n1,a,q\n2,b,r\n", encoding="utf-8")
    (tmp_path / "fail_apply").write_text(
        "NOT NULL constraint failed: t.extra\n", encoding="utf-8"
    )
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in err
    assert "  NOT NULL constraint failed: t.extra" in err

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(str(duckdb_path) + ".next")

    profile_paths = []
    with open(model_dir / "profiles.yml", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                v = s[5:].strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                profile_paths.append(v)
    assert profile_paths == [str(duckdb_path)]

    after_fail = snapshot(str(model_dir))
    assert set(after_fail) == set(after_second)
    assert after_fail == after_second

    new_dirs = dirs_in(model_dir.parent) - parent_dirs_before
    assert not new_dirs

    # Failing compile
    (tmp_path / "fail_apply").unlink()
    (w / "sources" / "t.csv").write_text(
        "id,x,extra,city\n1,a,q,Oslo\n", encoding="utf-8"
    )
    (tmp_path / "fail_compile").write_text("", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 1
    after_compile_fail = snapshot(str(model_dir))
    assert after_compile_fail == after_second
    for rel, data in after_compile_fail.items():
        assert b"city" not in data, rel

    # Fresh workspace, compile fails, no model folder left behind
    w2 = tmp_path / "w2"
    make_workspace(w2, tmp_path / "out2.duckdb", "id\n1\n")
    assert not (w2 / "model").exists()
    rc = build_task.main(["build", "--workspace", str(w2)])
    capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()