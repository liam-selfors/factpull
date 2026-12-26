# hotdocs-criterion: sha256:eccf07ca80d28bc7ae2e3a32b2c612112dcb392659e06851b2c12b049aea6b0f
import importlib.util
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _record_loader(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _write_fake_dmt(tmp_path, template, log):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(template):
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.dmt_audit VALUES ('a', 'success', "
            "TIMESTAMPTZ '2026-01-01 00:00:00+00')"
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _set_template_audit(template, inv, ts):
    con = duckdb.connect(str(template))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, 'success', CAST(? AS TIMESTAMPTZ))",
            [inv, ts],
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _read_db(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        audit = sorted(r[0] for r in con.execute("SELECT invocation_id FROM main.dmt_audit").fetchall())
        ids = sorted(r[0] for r in con.execute("SELECT id FROM main.t").fetchall())
    finally:
        con.close()
    return audit, ids


def test_ac_build_021(tmp_path, monkeypatch, capsys):
    repo_root = str(_repo_root())

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv = w / "sources" / "t.csv"
    csv.write_text("id\n1\n", encoding="utf-8")
    db_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    _make_template(template)
    log = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, template, log)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    argv = ["build", "--workspace", str(w)]

    assert build_task.main(argv, repo_root=repo_root) == 0

    csv.write_text("id\n2\n", encoding="utf-8")
    _set_template_audit(template, "b", "2026-01-02 00:00:00+00")
    assert build_task.main(argv, repo_root=repo_root) == 0

    csv.write_text("id\n3\n", encoding="utf-8")
    _set_template_audit(template, "c", "2026-01-03 00:00:00+00")
    assert build_task.main(argv, repo_root=repo_root) == 0

    audit, ids = _read_db(db_path)
    assert audit == ["a", "b", "c"]
    assert ids == [3]

    csv.write_text("id\n4\n", encoding="utf-8")
    _set_template_audit(template, "d", "2026-01-04 00:00:00+00")

    rl = _record_loader(repo_root)
    calls = tmp_path / "carry_calls.log"

    def stub_carry_audit(previous_path, next_path, *, repo_root="."):
        with open(calls, "a", encoding="utf-8") as f:
            f.write(str(previous_path) + "\t" + str(next_path) + "\n")
        raise rl.LoadError("boom")

    monkeypatch.setattr(rl, "carry_audit", stub_carry_audit)

    capsys.readouterr()
    code = build_task.main(argv, repo_root=repo_root)
    err = capsys.readouterr().err

    assert code == 1
    assert "factpull: load failed: boom" in err
    assert calls.exists()

    audit, ids = _read_db(db_path)
    assert audit == ["a", "b", "c"]
    assert ids == [3]
    assert not os.path.exists(str(db_path) + ".next")