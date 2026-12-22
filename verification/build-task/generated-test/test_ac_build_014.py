# hotdocs-criterion: sha256:f2d161225883c522186bd79e91f61688ef7cb6eb951ec422611a7dd81b0c47e7
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_template(template_path, ddl):
    template_path = Path(template_path)
    for p in (template_path, Path(str(template_path) + ".wal")):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(template_path))
    try:
        con.execute(ddl)
    finally:
        con.close()
    wal = Path(str(template_path) + ".wal")
    assert not wal.exists()


def _write_fake_dmt(tmp_path, log_path, template_path, fail_flag_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "FAIL_FLAG = " + repr(str(fail_flag_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "        if target:\n"
        "            shutil.copyfile(TEMPLATE, target)\n"
        "    if os.path.exists(FAIL_FLAG):\n"
        "        sys.stderr.write('NOT NULL constraint failed: t.extra\\n')\n"
        "        sys.stderr.flush()\n"
        "        sys.exit(1)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main.t ORDER BY 1").fetchall()
    finally:
        con.close()


def _profile_path_value(w):
    text = (Path(w) / "model" / "profiles.yml").read_text(encoding="utf-8")
    values = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("path:"):
            v = s[len("path:"):].strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            values.append(v)
    return values


def test_ac_build_014_duckdb_swap_keeps_previous_on_apply_failure(tmp_path, monkeypatch, capfd):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "factpull.duckdb"
    next_path = Path(str(duckdb_path) + ".next")
    template = tmp_path / "template.duckdb"
    log_path = tmp_path / "dmt.log"
    fail_flag = tmp_path / "fail_apply.flag"

    toml = (
        "[sources]\n"
        "paths = [" + json.dumps(str(sources)) + "]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    fake = _write_fake_dmt(tmp_path, log_path, template, fail_flag)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    repo_root = _repo_root()

    # Build 1
    (sources / "t.csv").write_text("id,x\n1,a\n", encoding="utf-8")
    _make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR)")
    capfd.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capfd.readouterr()
    assert rc == 0, (out, err)
    assert _rows(duckdb_path) == [(1, "a")]
    assert not next_path.exists()
    assert str(duckdb_path) in _profile_path_value(w)

    # Build 2: new required column
    (sources / "t.csv").write_text("id,x,extra\n1,a,q\n", encoding="utf-8")
    _make_template(template, "CREATE TABLE main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL)")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capfd.readouterr()
    assert rc == 0, (out, err)
    assert _rows(duckdb_path) == [(1, "a", "q")]
    assert not next_path.exists()

    # Build 3: apply fails
    (sources / "t.csv").write_text("id,x,extra\n1,a,q\n2,b,r\n", encoding="utf-8")
    fail_flag.write_text("1", encoding="utf-8")
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capfd.readouterr()
    assert rc == 1, (out, err)
    assert "factpull: dmt apply failed (exit 1)" in err
    assert "  NOT NULL constraint failed: t.extra" in err
    assert _rows(duckdb_path) == [(1, "a", "q")]
    assert not next_path.exists()
    assert str(duckdb_path) in _profile_path_value(w)