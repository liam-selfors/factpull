# hotdocs-criterion: sha256:4734783236066f36dd6324c0ddf8ca7faaf3e9078bf437271137ec52aa2bc21d
import importlib.util
import json
import os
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


def record_loader_module():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    tpl = " + repr(str(template_path)) + "\n"
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip()\n"
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                        target = target[1:-1]\n"
        "        if target:\n"
        "            shutil.copyfile(tpl, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def set_template_row(template_path, invocation_id, started_at):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, 'success', CAST(? AS TIMESTAMPTZ))",
            [invocation_id, started_at],
        )
    finally:
        con.close()


def read_db(duckdb_path):
    con = duckdb.connect(str(duckdb_path))
    try:
        audit = sorted(r[0] for r in con.execute("SELECT invocation_id FROM main.dmt_audit").fetchall())
        rows = [tuple(r) for r in con.execute("SELECT id FROM main.t").fetchall()]
    finally:
        con.close()
    return audit, rows


def test_ac_build_021(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE main.dmt_audit (invocation_id VARCHAR PRIMARY KEY, "
            "status VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.dmt_audit VALUES ('a', 'success', "
            "CAST('2026-01-01 00:00:00+00' AS TIMESTAMPTZ))"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rl = record_loader_module()

    argv = ["build", "--workspace", str(workspace)]

    assert build_task.main(argv) == 0, capsys.readouterr().err

    csv_path.write_text("id\n2\n", encoding="utf-8")
    set_template_row(template_path, "b", "2026-01-02 00:00:00+00")
    assert build_task.main(argv) == 0, capsys.readouterr().err

    csv_path.write_text("id\n3\n", encoding="utf-8")
    set_template_row(template_path, "c", "2026-01-03 00:00:00+00")
    assert build_task.main(argv) == 0, capsys.readouterr().err

    audit, rows = read_db(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert rows == [(3,)]

    csv_path.write_text("id\n4\n", encoding="utf-8")
    set_template_row(template_path, "d", "2026-01-04 00:00:00+00")

    stub_log = tmp_path / "carry_audit.log"

    def carry_audit_stub(previous_path, next_path, *, repo_root="."):
        with open(str(stub_log), "a", encoding="utf-8") as f:
            f.write(str(previous_path) + "\n")
        raise rl.LoadError("boom")

    monkeypatch.setattr(rl, "carry_audit", carry_audit_stub)

    capsys.readouterr()
    code = build_task.main(argv)
    err = capsys.readouterr().err
    assert code == 1
    assert "factpull: load failed: boom" in err
    assert stub_log.exists()

    audit, rows = read_db(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert rows == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")