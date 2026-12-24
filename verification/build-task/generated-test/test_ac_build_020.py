# hotdocs-criterion: sha256:dc8a76f3a3a50a8a5de5f1cb7c71d93a7347b27a910840e9be0a8f149fa0b374
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt"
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
        "        target = None",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip().strip(\"'\\\"\")",
        "        if target:",
        "            shutil.copyfile(tpl, target)",
        "fail = os.path.join(TMP, 'fail.txt')",
        "if os.path.exists(fail):",
        "    with open(fail, encoding='utf-8') as f:",
        "        spec = f.read().split('\\n', 1)",
        "    if spec[0] == cmd:",
        "        if len(spec) > 1 and spec[1]:",
        "            sys.stderr.write(spec[1] + '\\n')",
        "        sys.exit(1)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(ws, duckdb_path):
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "sources").mkdir(exist_ok=True)
    text = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(text, encoding="utf-8")


def _make_template(tmp_path, ddl):
    p = tmp_path / "template.duckdb"
    for q in (p, Path(str(p) + ".wal")):
        if q.exists():
            q.unlink()
    con = duckdb.connect(str(p))
    con.execute(ddl)
    con.close()


def _set_fail(tmp_path, cmd, message=""):
    f = tmp_path / "fail.txt"
    if cmd is None:
        if f.exists():
            f.unlink()
        return
    f.write_text(cmd + "\n" + message, encoding="utf-8")


def _snapshot(model_dir):
    out = {}
    for root, _dirs, files in os.walk(model_dir):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, model_dir).replace(os.sep, "/")
            with open(full, "rb") as fh:
                out[rel] = fh.read()
    return out


def _dirs_in(path):
    return {e.name for e in os.scandir(path) if e.is_dir()}


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    repo_root = _repo_root()
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    w = tmp_path / "w"
    duckdb_path = tmp_path / "out.duckdb"
    _make_workspace(w, duckdb_path)
    csv = w / "sources" / "t.csv"
    model_dir = w / "model"

    # First build
    csv.write_bytes(b"id,x\n1,a\n")
    _make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    _set_fail(tmp_path, None)
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out1 = capsys.readouterr()
    assert rc == 0, out1.err

    # Second build
    csv.write_bytes(b"id,x,extra\n1,a,q\n")
    _make_template(
        tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)"
    )
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out2 = capsys.readouterr()
    assert rc == 0, out2.err

    snapshot = _snapshot(str(model_dir))
    assert snapshot
    dirs_before = _dirs_in(str(w))

    # Third build: apply fails
    csv.write_bytes(b"id,x,extra\n1,a,q\n2,b,r\n")
    _set_fail(tmp_path, "apply", "NOT NULL constraint failed: t.extra")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out3 = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in out3.err
    assert "  NOT NULL constraint failed: t.extra" in out3.err

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(str(duckdb_path) + ".next")

    profiles = (model_dir / "profiles.yml").read_text(encoding="utf-8")
    paths = []
    for line in profiles.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            paths.append(s[len("path:"):].strip().strip("'\""))
    assert paths == [str(duckdb_path)]

    assert _snapshot(str(model_dir)) == snapshot
    assert _dirs_in(str(w)) <= dirs_before

    # Fourth build: compile fails
    csv.write_bytes(b"id,x,extra,city\nn1,a,q,Oslo\n".replace(b"nn1", b"1"))
    _set_fail(tmp_path, "compile")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    capsys.readouterr()
    assert rc == 1
    after = _snapshot(str(model_dir))
    assert after == snapshot
    for rel, data in after.items():
        assert b"city" not in data, rel

    # w2: no model folder, compile fails
    w2 = tmp_path / "w2"
    _make_workspace(w2, tmp_path / "w2.duckdb")
    (w2 / "sources" / "t.csv").write_bytes(b"id\n1\n")
    _set_fail(tmp_path, "compile")
    assert not (w2 / "model").exists()
    rc = build_task.main(["build", "--workspace", str(w2)], repo_root=repo_root)
    capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()