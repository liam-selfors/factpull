# hotdocs-criterion: sha256:a479d9cf09aacd9c505b90db9c09e4d815bb249530a3ee46ed47367fe6fe4f96
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


DMT_SCRIPT_BODY = '''
import os
import shutil
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
with open(os.path.join(base, "dmt.log"), "a") as f:
    f.write(cmd + chr(10))

if cmd == "apply":
    tpl = os.path.join(base, "template.duckdb")
    if os.path.exists(tpl):
        target = None
        with open("profiles.yml", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("path:"):
                    target = s[5:].strip().strip(chr(39) + chr(34))
                    break
        if target:
            if os.path.exists(target):
                os.remove(target)
            shutil.copyfile(tpl, target)
    if os.path.exists(os.path.join(base, "fail_apply")):
        sys.stderr.write("NOT NULL constraint failed: t.extra" + chr(10))
        sys.exit(1)
    sys.exit(0)

if cmd == "compile":
    if os.path.exists(os.path.join(base, "fail_compile")):
        sys.exit(1)
    sys.exit(0)

if cmd == "test":
    sys.stdout.write("Tests: 1 passed, 0 failed, 0 errored" + chr(10))
    sys.exit(0)

sys.exit(0)
'''


def write_fake_dmt(tmp_path):
    path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "base = " + repr(str(tmp_path)) + "\n"
        + DMT_SCRIPT_BODY
    )
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_workspace(ws, duckdb_path):
    ws.mkdir()
    (ws / "sources").mkdir()
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + '"' + str(duckdb_path) + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")


def write_csv(ws, text):
    (ws / "sources" / "t.csv").write_text(text, encoding="utf-8")


def make_template(tmp_path, sql):
    tpl = tmp_path / "template.duckdb"
    for p in (tpl, Path(str(tpl) + ".wal")):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(tpl))
    try:
        con.execute(sql)
    finally:
        con.close()


def snapshot(d):
    return {
        p.relative_to(d).as_posix(): p.read_bytes()
        for p in d.rglob("*")
        if p.is_file()
    }


def read_rows(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    dmt = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    w = tmp_path / "w"
    duckdb_path = tmp_path / "out.duckdb"
    make_workspace(w, duckdb_path)

    # First build
    write_csv(w, "id,x\n1,a\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err

    # Second build
    write_csv(w, "id,x,extra\n1,a,q\n")
    make_template(
        tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)"
    )
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert read_rows(duckdb_path) == [(1, "a", "q")]

    model_dir = w / "model"
    after_second = snapshot(model_dir)
    dirs_before = {p.name for p in w.iterdir() if p.is_dir()}

    # Third build: apply fails
    write_csv(w, "id,x,extra\n1,a,q\n2,b,r\n")
    (tmp_path / "fail_apply").write_text("", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not Path(str(duckdb_path) + ".next").exists()

    profiles_text = (model_dir / "profiles.yml").read_text(encoding="utf-8")
    path_values = []
    for line in profiles_text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            path_values.append(s[5:].strip().strip("'\""))
    assert path_values == [str(duckdb_path)]

    assert snapshot(model_dir) == after_second
    dirs_after = {p.name for p in w.iterdir() if p.is_dir()}
    assert dirs_after <= dirs_before, dirs_after - dirs_before

    # Fourth build: compile fails
    (tmp_path / "fail_apply").unlink()
    (tmp_path / "fail_compile").write_text("", encoding="utf-8")
    write_csv(w, "id,x,extra,city\n1,a,q,Oslo\n")
    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 1
    after_fourth = snapshot(model_dir)
    assert after_fourth == after_second
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Fresh workspace with no model folder; compile fails
    w2 = tmp_path / "w2"
    make_workspace(w2, tmp_path / "out2.duckdb")
    write_csv(w2, "id\n1\n")
    assert not (w2 / "model").exists()
    rc = build_task.main(["build", "--workspace", str(w2)])
    capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()