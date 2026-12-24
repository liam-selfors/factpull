# hotdocs-criterion: sha256:fb544208743accec2e0835fb0c2cb5f142837ea570a268cbee05ee119bb28c61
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


def _dependency_path(repo_root, slug):
    module_name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    if not base.is_dir():
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _record_loader(repo_root):
    path = _dependency_path(repo_root, "record-loader")
    existing = sys.modules.get("record_loader")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _set_template_row(template_path, invocation_id, started_at):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE IF NOT EXISTS main.t (id INTEGER)")
        con.execute(
            "CREATE TABLE IF NOT EXISTS main.dmt_audit "
            "(invocation_id VARCHAR PRIMARY KEY, status VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, 'success', CAST(? AS TIMESTAMPTZ))",
            [invocation_id, started_at],
        )
    finally:
        con.close()


def _audit_ids(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT invocation_id FROM main.dmt_audit").fetchall()
    finally:
        con.close()
    return sorted(r[0] for r in rows)


def _t_rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute("SELECT id FROM main.t").fetchall()
    finally:
        con.close()
    return [tuple(r) for r in rows]


def test_ac_build_021_carry_audit_and_failure_leaves_previous(tmp_path, monkeypatch, capsys):
    repo_root = os.getcwd()

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    log_path = tmp_path / "dmt.log"
    _set_template_row(template_path, "a", "2026-01-01 00:00:00+00")

    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    argv = ["build", "--workspace", str(w)]

    rc1 = build_task.main(argv, repo_root=repo_root)
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err

    csv_path.write_text("id\n2\n", encoding="utf-8")
    _set_template_row(template_path, "b", "2026-01-02 00:00:00+00")
    rc2 = build_task.main(argv, repo_root=repo_root)
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err

    csv_path.write_text("id\n3\n", encoding="utf-8")
    _set_template_row(template_path, "c", "2026-01-03 00:00:00+00")
    rc3 = build_task.main(argv, repo_root=repo_root)
    out3 = capsys.readouterr()
    assert rc3 == 0, out3.err

    assert _audit_ids(duckdb_path) == ["a", "b", "c"]
    assert _t_rows(duckdb_path) == [(3,)]

    csv_path.write_text("id\n4\n", encoding="utf-8")
    _set_template_row(template_path, "d", "2026-01-04 00:00:00+00")

    record_loader = _record_loader(repo_root)
    load_error = record_loader.LoadError

    def failing_carry_audit(previous_path, next_path, *, repo_root="."):
        raise load_error("boom")

    monkeypatch.setattr(record_loader, "carry_audit", failing_carry_audit)

    rc4 = build_task.main(argv, repo_root=repo_root)
    out4 = capsys.readouterr()
    assert rc4 == 1, out4.err
    assert "factpull: load failed: boom" in out4.err

    assert _audit_ids(duckdb_path) == ["a", "b", "c"]
    assert _t_rows(duckdb_path) == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")