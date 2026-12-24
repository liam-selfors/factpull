# hotdocs-criterion: sha256:4db51da51ec281312ca683b1edfd4161b7dce6aaab0ecb3613111935abfcd7c1
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_config(workspace, duckdb_path):
    text = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")


def write_csv(workspace, text):
    src = workspace / "sources"
    src.mkdir(parents=True, exist_ok=True)
    (src / "t.csv").write_bytes(text.encode("utf-8"))


def make_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    control = tmp_path / "dmt_fail.txt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log)),
        "TEMPLATE = " + repr(str(template)),
        "CONTROL = " + repr(str(control)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    dest = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                dest = s[5:].strip()",
        "                if len(dest) >= 2 and dest[0] == dest[-1] and dest[0] in ('\"', \"'\"):",
        "                    dest = dest[1:-1]",
        "    if dest:",
        "        shutil.copyfile(TEMPLATE, dest)",
        "if os.path.exists(CONTROL):",
        "    with open(CONTROL, encoding='utf-8') as f:",
        "        parts = f.read().split('\\n', 1)",
        "    if parts[0] == arg:",
        "        if len(parts) > 1 and parts[1]:",
        "            sys.stderr.write(parts[1] + '\\n')",
        "        sys.exit(1)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, control, template


def make_template(template, ddl):
    for p in (str(template), str(template) + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(str(template))
    try:
        con.execute(ddl)
    finally:
        con.close()


def snapshot(model_dir):
    result = {}
    for root, _dirs, files in os.walk(str(model_dir)):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, str(model_dir)).replace(os.sep, "/")
            with open(full, "rb") as f:
                result[rel] = f.read()
    return result


def dirs_in(path):
    return {e for e in os.listdir(str(path)) if os.path.isdir(os.path.join(str(path), e))}


def profile_path(model_dir):
    text = (model_dir / "profiles.yml").read_text(encoding="utf-8")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            v = s[5:].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            return v
    return None


def test_ac_build_020_failed_build_keeps_database_and_project(tmp_path, monkeypatch, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    script, control, template = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "f.duckdb"
    write_config(w, duckdb_path)
    model_dir = w / "model"

    # First build
    write_csv(w, "id,x\n1,a\n")
    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0, capsys.readouterr()

    # Second build
    write_csv(w, "id,x,extra\n1,a,q\n")
    make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0, capsys.readouterr()

    after_second = snapshot(model_dir)
    assert after_second
    parent_dirs_before = dirs_in(model_dir.parent)
    capsys.readouterr()

    # Third build: apply fails
    write_csv(w, "id,x,extra\n1,a,q\n2,b,r\n")
    control.write_text("apply\nNOT NULL constraint failed: t.extra", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    captured = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in captured.err
    assert "  NOT NULL constraint failed: t.extra" in captured.err

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT * FROM main.t").fetchall()
    finally:
        con.close()
    assert rows == [(1, "a", "q")]

    assert not os.path.exists(str(duckdb_path) + ".next")
    assert profile_path(model_dir) == str(duckdb_path)
    assert snapshot(model_dir) == after_second
    assert dirs_in(model_dir.parent) <= parent_dirs_before

    # Fourth build: compile fails
    write_csv(w, "id,x,extra,city\n1,a,q,Oslo\n")
    control.write_text("compile\n", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    capsys.readouterr()
    assert rc == 1
    after_fourth = snapshot(model_dir)
    assert after_fourth == after_second
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Fresh workspace without a model folder: compile fails
    w2 = tmp_path / "w2"
    w2.mkdir()
    write_config(w2, tmp_path / "f2.duckdb")
    write_csv(w2, "id\n1\n")
    control.write_text("compile\n", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w2)], repo_root=str(repo_root))
    capsys.readouterr()
    assert rc == 1
    assert not os.path.exists(str(w2 / "model"))