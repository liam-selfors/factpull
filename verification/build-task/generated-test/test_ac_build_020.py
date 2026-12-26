# hotdocs-criterion: sha256:1d2a606fb1e8da0a4c4c6c82eccbd6ce6d109bfd8924cd2fd9a9e535fdfe396b
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log)),
        "TEMPLATE = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[len('path:'):].strip()",
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):",
        "                    q = path[0]",
        "                    path = path[1:-1]",
        "                    if q == \"'\":",
        "                        path = path.replace(\"''\", \"'\")",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "fail_on = os.environ.get('FAKE_DMT_FAIL_ON', '')",
        "if fail_on and cmd == fail_on:",
        "    msg = os.environ.get('FAKE_DMT_STDERR', '')",
        "    if msg:",
        "        sys.stderr.write(msg + '\\n')",
        "    sys.exit(1)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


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


def make_workspace(ws, duckdb_path):
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "sources").mkdir(exist_ok=True)
    text = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(text, encoding="utf-8")


def write_csv(ws, text):
    (ws / "sources" / "t.csv").write_bytes(text.encode("utf-8"))


def snapshot(folder):
    result = {}
    for root, _dirs, files in os.walk(folder):
        for name in files:
            p = Path(root) / name
            result[p.relative_to(folder).as_posix()] = p.read_bytes()
    return result


def dirs_in(folder):
    return {p.name for p in Path(folder).iterdir() if p.is_dir()}


def profile_path(text):
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            path = s[len("path:"):].strip()
            if len(path) >= 2 and path[0] == path[-1] and path[0] in ("\"", "'"):
                q = path[0]
                path = path[1:-1]
                if q == "'":
                    path = path.replace("''", "'")
            return path
    return None


def read_t(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def test_ac_build_020(tmp_path, monkeypatch, capsys):
    script = write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    monkeypatch.delenv("FAKE_DMT_FAIL_ON", raising=False)
    monkeypatch.delenv("FAKE_DMT_STDERR", raising=False)

    w = tmp_path / "w"
    duckdb_path = tmp_path / "w.duckdb"
    make_workspace(w, duckdb_path)
    model_dir = w / "model"

    # First build
    write_csv(w, "id,x\n1,a\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err

    # Second build
    write_csv(w, "id,x,extra\n1,a,q\n")
    make_template(tmp_path, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert read_t(duckdb_path) == [(1, "a", "q")]

    after_second = snapshot(model_dir)
    assert after_second
    dirs_before = dirs_in(w)

    # Third build: apply fails
    write_csv(w, "id,x,extra\n1,a,q\n2,b,r\n")
    monkeypatch.setenv("FAKE_DMT_FAIL_ON", "apply")
    monkeypatch.setenv("FAKE_DMT_STDERR", "NOT NULL constraint failed: t.extra")
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt apply failed (exit 1)" in out.err
    assert "  NOT NULL constraint failed: t.extra" in out.err
    assert read_t(duckdb_path) == [(1, "a", "q")]
    assert not Path(str(duckdb_path) + ".next").exists()
    profiles_text = (model_dir / "profiles.yml").read_text(encoding="utf-8")
    assert profile_path(profiles_text) == str(duckdb_path)
    assert snapshot(model_dir) == after_second
    assert dirs_in(w) <= dirs_before

    # Fourth build: compile fails
    write_csv(w, "id,x,extra,city\n1,a,q,Oslo\n")
    monkeypatch.setenv("FAKE_DMT_FAIL_ON", "compile")
    monkeypatch.delenv("FAKE_DMT_STDERR", raising=False)
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 1
    after_fourth = snapshot(model_dir)
    assert after_fourth == after_second
    for rel, data in after_fourth.items():
        assert b"city" not in data, rel

    # Fresh workspace with no model folder, compile fails
    w2 = tmp_path / "w2"
    duckdb_path2 = tmp_path / "w2.duckdb"
    make_workspace(w2, duckdb_path2)
    write_csv(w2, "id\n1\n")
    assert not (w2 / "model").exists()
    rc = build_task.main(["build", "--workspace", str(w2)])
    out = capsys.readouterr()
    assert rc == 1
    assert not (w2 / "model").exists()