# hotdocs-criterion: sha256:58945b1b303de8bfc960bfa7bef5f9a18187e964e4445c337d850947233ac641
import os
import stat
import sys

import duckdb

import build_task


def write_text(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8", newline="") as f:
        f.write(text)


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
    write_text(os.path.join(str(workspace), "factpull.toml"), text)


def write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    mode_path = str(tmp_path / "dmt_mode.txt")
    script_path = str(tmp_path / "fake_dmt")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "MODE = " + repr(mode_path),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "mode = ''",
        "if os.path.exists(MODE):",
        "    with open(MODE) as f:",
        "        mode = f.read().strip()",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip(chr(39) + chr(34))",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'compile' and mode == 'fail_compile':",
        "    sys.exit(1)",
        "if cmd == 'apply' and mode == 'fail_apply':",
        "    sys.stderr.write('NOT NULL constraint failed: t.extra\\n')",
        "    sys.exit(1)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    write_text(script_path, "\n".join(lines) + "\n")
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, mode_path


def set_mode(mode_path, mode):
    write_text(mode_path, mode)


def make_template(tmp_path, ddl):
    template = str(tmp_path / "template.duckdb")
    for p in (template, template + ".wal"):
        if os.path.exists(p):
            os.remove(p)
    con = duckdb.connect(template)
    try:
        con.execute(ddl)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def read_rows(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return [tuple(r) for r in con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()]
    finally:
        con.close()


def profiles_path_value(workspace):
    path = os.path.join(str(workspace), "model", "profiles.yml")
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("path:"):
                return s[len("path:"):].strip().strip("'\"")
    return None


def snapshot(folder):
    result = {}
    for root, _dirs, files in os.walk(str(folder)):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, str(folder)).replace(os.sep, "/")
            with open(full, "rb") as f:
                result[rel] = f.read()
    return result


def dirs_in(folder):
    return {n for n in os.listdir(str(folder)) if os.path.isdir(os.path.join(str(folder), n))}


def test_ac_build_014_next_database_swap_and_rollback(tmp_path, monkeypatch, capsys):
    script, mode_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)

    w = tmp_path / "w"
    os.makedirs(str(w))
    duckdb_path = str(tmp_path / "out.duckdb")
    write_config(w, duckdb_path)
    csv_path = w / "sources" / "t.csv"
    model_dir = w / "model"

    # First build
    write_text(csv_path, "id,x\n1,a\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    set_mode(mode_path, "")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert read_rows(duckdb_path) == [(1, "a")]
    assert not os.path.exists(duckdb_path + ".next")
    assert profiles_path_value(w) == duckdb_path

    # Second build: new required column
    write_text(csv_path, "id,x,extra\n1,a,q\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")

    after_second = snapshot(model_dir)
    dirs_before = dirs_in(w)

    # Third build: apply fails
    write_text(csv_path, "id,x,extra\n1,a,q\n2,b,r\n")
    set_mode(mode_path, "fail_apply")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err
    assert read_rows(duckdb_path) == [(1, "a", "q")]
    assert not os.path.exists(duckdb_path + ".next")
    assert profiles_path_value(w) == duckdb_path
    after_third = snapshot(model_dir)
    for rel, data in after_second.items():
        assert rel in after_third, rel
        assert after_third[rel] == data, rel
    assert set(after_third) == set(after_second)
    assert dirs_in(w) <= dirs_before

    # Fourth build: compile fails
    write_text(csv_path, "id,x,extra,city\n1,a,q,Oslo\n")
    set_mode(mode_path, "fail_compile")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    after_fourth = snapshot(model_dir)
    for rel, data in after_second.items():
        assert rel in after_fourth, rel
        assert after_fourth[rel] == data, rel
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Workspace w2 without model folder, compile fails
    w2 = tmp_path / "w2"
    os.makedirs(str(w2))
    write_config(w2, str(tmp_path / "out2.duckdb"))
    write_text(w2 / "sources" / "t.csv", "id\n1\n")
    set_mode(mode_path, "fail_compile")
    rc = build_task.main(["build", "--workspace", str(w2)])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err
    assert not os.path.exists(str(w2 / "model"))