# hotdocs-criterion: sha256:478be3b207f9881f8ba58b93016491ac17e86f66b23cd8126daa6600af131fa1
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


def _tool_gen():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _dependency(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in '\\'\"':\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        if not os.path.isabs(target):\n"
        "            target = os.path.join(os.getcwd(), target)\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(template_path):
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
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _replace_template_row(template_path, inv, ts):
    con = duckdb.connect(str(template_path))
    try:
        con.execute("DELETE FROM main.dmt_audit")
        con.execute(
            "INSERT INTO main.dmt_audit VALUES (?, 'success', CAST(? AS TIMESTAMPTZ))",
            [inv, ts],
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _read_state(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        audit = [r[0] for r in con.execute(
            "SELECT invocation_id FROM main.dmt_audit ORDER BY invocation_id"
        ).fetchall()]
        t_rows = [tuple(r) for r in con.execute("SELECT id FROM main.t ORDER BY id").fetchall()]
    finally:
        con.close()
    return audit, t_rows


def test_ac_build_021_audit_carried_and_failed_carry_leaves_previous(tmp_path, monkeypatch, capsys):
    gen = _tool_gen()
    repo_root = str(gen.parent)

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id\n1\n")
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template_path = tmp_path / "template.duckdb"
    _make_template(template_path)

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    argv = ["build", "--workspace", str(w)]

    rc1 = build_task.main(argv, repo_root=repo_root)
    out = capsys.readouterr()
    assert rc1 == 0, out.err

    csv_path.write_bytes(b"id\n2\n")
    _replace_template_row(template_path, "b", "2026-01-02 00:00:00+00")
    rc2 = build_task.main(argv, repo_root=repo_root)
    out = capsys.readouterr()
    assert rc2 == 0, out.err

    csv_path.write_bytes(b"id\n3\n")
    _replace_template_row(template_path, "c", "2026-01-03 00:00:00+00")
    rc3 = build_task.main(argv, repo_root=repo_root)
    out = capsys.readouterr()
    assert rc3 == 0, out.err

    audit, t_rows = _read_state(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t_rows == [(3,)]

    # Failure while carrying the audit history.
    csv_path.write_bytes(b"id\n4\n")
    _replace_template_row(template_path, "d", "2026-01-04 00:00:00+00")

    record_loader = _dependency(gen, "record-loader")
    stub_log = tmp_path / "carry_audit.log"

    def carry_audit(previous_path, next_path, *, repo_root="."):
        with open(str(stub_log), "a", encoding="utf-8") as f:
            f.write(str(previous_path) + "\t" + str(next_path) + "\n")
        raise record_loader.LoadError("boom")

    monkeypatch.setattr(record_loader, "carry_audit", carry_audit)

    rc4 = build_task.main(argv, repo_root=repo_root)
    out = capsys.readouterr()
    assert rc4 == 1
    assert "factpull: load failed: boom" in out.err
    assert stub_log.exists()
    assert stub_log.read_text(encoding="utf-8").strip() != ""

    audit, t_rows = _read_state(duckdb_path)
    assert audit == ["a", "b", "c"]
    assert t_rows == [(3,)]
    assert not os.path.exists(str(duckdb_path) + ".next")