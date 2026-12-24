# hotdocs-criterion: sha256:1ecca2894c0203bf0c595043dd8029dc1a2532e7faadfd52f2feac2f683fbced
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import duckdb

import build_task


FAKE_BODY = r'''
import json
import os
import shutil
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
with open(LOG, "a", encoding="utf-8") as fh:
    fh.write(cmd + "\n")

if cmd == "apply" and os.path.exists(TEMPLATE):
    target = None
    if os.path.exists("profiles.yml"):
        with open("profiles.yml", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s.startswith("path:"):
                    target = s[len("path:"):].strip()
                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('"', "'"):
                        target = target[1:-1]
    if target:
        shutil.copyfile(TEMPLATE, target)

if os.path.exists(CONTROL):
    with open(CONTROL, encoding="utf-8") as fh:
        ctl = json.load(fh)
    if ctl.get("cmd") == cmd:
        sys.stderr.write(ctl.get("stderr", ""))
        sys.stderr.flush()
        sys.exit(int(ctl.get("code", 1)))

if cmd == "test":
    print("Tests: 1 passed, 0 failed, 0 errored")
sys.exit(0)
'''


def write_fake_dmt(tmp_path):
    fake = tmp_path / "fake_dmt"
    header = (
        "#!" + sys.executable + "\n"
        + "LOG = " + repr(str(tmp_path / "dmt.log")) + "\n"
        + "TEMPLATE = " + repr(str(tmp_path / "template.duckdb")) + "\n"
        + "CONTROL = " + repr(str(tmp_path / "dmt_control.json")) + "\n"
    )
    fake.write_text(header + FAKE_BODY, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return fake


def set_control(tmp_path, control):
    path = tmp_path / "dmt_control.json"
    if control is None:
        if path.exists():
            path.unlink()
    else:
        path.write_text(json.dumps(control), encoding="utf-8")


def make_template(tmp_path, ddl):
    template = tmp_path / "template.duckdb"
    for p in (template, Path(str(template) + ".wal")):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
    finally:
        con.close()


def make_workspace(w, duckdb_path):
    (w / "sources").mkdir(parents=True)
    text = (
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n"
        + "[model]\n"
        + 'provider = "none"\n'
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(text, encoding="utf-8")


def write_csv(w, content):
    (w / "sources" / "t.csv").write_bytes(content.encode("utf-8"))


def snapshot_files(folder):
    result = {}
    for root, _dirs, files in os.walk(folder):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder).replace(os.sep, "/")
            with open(full, "rb") as fh:
                result[rel] = fh.read()
    return result


def dirs_in(folder):
    return {p.name for p in Path(folder).iterdir() if p.is_dir()}


def profile_path(profiles_file):
    for line in Path(profiles_file).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("path:"):
            value = s[len("path:"):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            return value
    return None


def read_rows(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT id, x, extra FROM main.t ORDER BY id").fetchall()
    finally:
        con.close()


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    fake = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    set_control(tmp_path, None)

    w = tmp_path / "w"
    duckdb_path = tmp_path / "out.duckdb"
    make_workspace(w, duckdb_path)

    # First build.
    write_csv(w, "id,x\n1,a\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    assert build_task.main(["build", "--workspace", str(w)]) == 0

    # Second build.
    write_csv(w, "id,x,extra\n1,a,q\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    assert build_task.main(["build", "--workspace", str(w)]) == 0
    assert read_rows(duckdb_path) == [(1, "a", "q")]

    model_dir = w / "model"
    after_second = snapshot_files(model_dir)
    assert after_second
    dirs_before = dirs_in(w)
    capsys.readouterr()

    # Third build: apply fails.
    write_csv(w, "id,x,extra\n1,a,q\n2,b,r\n")
    set_control(tmp_path, {"cmd": "apply", "stderr": "NOT NULL constraint failed: t.extra\n", "code": 1})
    rc = build_task.main(["build", "--workspace", str(w)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in err
    assert "  NOT NULL constraint failed: t.extra" in err
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(str(duckdb_path) + ".next")
    assert profile_path(model_dir / "profiles.yml") == str(duckdb_path)
    assert snapshot_files(model_dir) == after_second
    assert dirs_in(w) - dirs_before == set()

    # Fourth build: compile fails.
    write_csv(w, "id,x,extra,city\n1,a,q,Oslo\n")
    set_control(tmp_path, {"cmd": "compile", "stderr": "", "code": 1})
    rc = build_task.main(["build", "--workspace", str(w)])
    capsys.readouterr()
    assert rc == 1
    now = snapshot_files(model_dir)
    assert now == after_second
    for rel, data in now.items():
        assert b"city" not in data, rel

    # Workspace with no model folder: compile fails.
    w2 = tmp_path / "w2"
    make_workspace(w2, tmp_path / "out2.duckdb")
    (w2 / "sources" / "t.csv").write_bytes(b"id\n1\n")
    assert not (w2 / "model").exists()
    rc = build_task.main(["build", "--workspace", str(w2)])
    capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()