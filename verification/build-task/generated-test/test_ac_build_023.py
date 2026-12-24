# hotdocs-criterion: sha256:b56e2e90c68cae6d4c1694a738b5755970ca29adbd94c453f31c54286118ea7f
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dependency_path(root, slug):
    module_name = slug.replace("-", "_")
    base = Path(root) / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_dependency(root, slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(root, slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    v = s[len('path:'):].strip()",
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                        v = v[1:-1]",
        "                    target = v",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(template_path):
    import duckdb

    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
        con.execute("CHECKPOINT")
    finally:
        con.close()


def test_ac_build_023_table_ingest_read_and_batches_called(tmp_path, monkeypatch):
    tool_root = _tool_root()
    monkeypatch.chdir(tool_root)

    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")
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
    _make_template(template_path)

    dmt_log = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, dmt_log, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    table_ingest = _load_dependency(tool_root, "table-ingest")
    assert sys.modules.get("table_ingest") is table_ingest

    calls_log = tmp_path / "calls.log"
    original_read_tables = table_ingest.read_tables
    original_table_batches = table_ingest.table_batches

    def wrapped_read_tables(sources, *args, **kwargs):
        sources = list(sources)
        ids = [field(s, "source_id") for s in sources]
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "read_tables", "source_ids": ids}) + "\n")
        return original_read_tables(sources, *args, **kwargs)

    def wrapped_table_batches(entity_types, tables, *args, **kwargs):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "table_batches"}) + "\n")
        return original_table_batches(entity_types, tables, *args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", wrapped_read_tables)
    monkeypatch.setattr(table_ingest, "table_batches", wrapped_table_batches)

    rc = build_task.main(["build", "--workspace", str(workspace)])

    assert rc == 0

    entries = []
    if calls_log.exists():
        for line in calls_log.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))

    read_calls = [e for e in entries if e["fn"] == "read_tables"]
    batch_calls = [e for e in entries if e["fn"] == "table_batches"]

    assert len(read_calls) == 1
    assert read_calls[0]["source_ids"] == ["sources/items.csv"]
    assert len(batch_calls) == 1