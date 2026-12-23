# hotdocs-criterion: sha256:ee18e79526ea9cdb43db56bc656c0b3e1cebcc66523897e88f6e904f85ae4fea
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


FAKE_BODY = r'''
def profile_path():
    try:
        with open("profiles.yml", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("path:"):
                    v = s[5:].strip()
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
                        v = v[1:-1]
                    return v
    except OSError:
        return None
    return None


cmd = sys.argv[1] if len(sys.argv) > 1 else ""
with open(LOG, "a", encoding="utf-8") as f:
    f.write(cmd + "\n")

if cmd == "compile":
    if os.path.exists(FAIL_COMPILE):
        sys.stderr.write("compile failed\n")
        sys.exit(1)
    sys.exit(0)

if cmd == "apply":
    dest = profile_path()
    if os.path.exists(TEMPLATE) and dest:
        shutil.copyfile(TEMPLATE, dest)
    if os.path.exists(FAIL_APPLY):
        sys.stderr.write("NOT NULL constraint failed: t.extra\n")
        sys.exit(1)
    sys.exit(0)

if cmd == "test":
    print("Tests: 1 passed, 0 failed, 0 errored")
    sys.exit(0)

sys.exit(0)
'''


def _write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    fail_apply = tmp_path / "fail_apply.flag"
    fail_compile = tmp_path / "fail_compile.flag"
    text = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "FAIL_APPLY = " + repr(str(fail_apply)) + "\n"
        + "FAIL_COMPILE = " + repr(str(fail_compile)) + "\n"
        + FAKE_BODY
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, template, fail_apply, fail_compile


def _make_template(template, sql):
    if template.exists():
        template.unlink()
    wal = Path(str(template) + ".wal")
    if wal.exists():
        wal.unlink()
    con = duckdb.connect(str(template))
    try:
        con.execute(sql)
    finally:
        con.close()


def _make_workspace(root, db_path):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")


def _snapshot(model_dir):
    snap = {}
    for dirpath, _dirs, files in os.walk(model_dir):
        for name in files:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, model_dir).replace(os.sep, "/")
            with open(full, "rb") as f:
                snap[rel] = f.read()
    return snap


def _dirs_in(path):
    return {e.name for e in os.scandir(path) if e.is_dir()}


def _profile_path(profiles):
    for line in profiles.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("path:"):
            v = s[5:].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
                v = v[1:-1]
            return v
    return None


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    repo_root = _repo_root()
    script, template, fail_apply, fail_compile = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    db = tmp_path / "out.duckdb"
    _make_workspace(w, db)
    csv = w / "sources" / "t.csv"
    model_dir = w / "model"

    # First build.
    csv.write_bytes(b"id,x\n1,a\n")
    _make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc == 0, out.err

    # Second build.
    csv.write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        template, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)"
    )
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc == 0, out.err

    snap = _snapshot(str(model_dir))
    assert snap, "the second build wrote no project files"
    dirs_before = _dirs_in(str(w))

    # Third build: apply fails.
    csv.write_bytes(b"id,x,extra\n1,a,q\n2,b,r\n")
    fail_apply.write_text("1", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err

    con = duckdb.connect(str(db), read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(str(db) + ".next")

    named = _profile_path(model_dir / "profiles.yml")
    assert named is not None
    assert os.path.abspath(named) == os.path.abspath(str(db))

    assert _snapshot(str(model_dir)) == snap
    assert _dirs_in(str(w)) - dirs_before == set()

    # Fourth build: compile fails.
    fail_apply.unlink()
    csv.write_bytes(b"id,x,extra,city\n1,a,q,Oslo\n")
    fail_compile.write_text("1", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()
    assert rc == 1
    after = _snapshot(str(model_dir))
    assert after == snap
    for rel, data in after.items():
        assert b"city" not in data, rel

    # Fresh workspace with no model folder, compile fails.
    w2 = tmp_path / "w2"
    db2 = tmp_path / "out2.duckdb"
    _make_workspace(w2, db2)
    (w2 / "sources" / "t.csv").write_bytes(b"id\n1\n")
    rc = build_task.main(["build", "--workspace", str(w2)], repo_root=repo_root)
    capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()