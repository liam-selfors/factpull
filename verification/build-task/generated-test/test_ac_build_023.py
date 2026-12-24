# hotdocs-criterion: sha256:61d1f38a442ce32f07c1acee64deab5b680ce9f5c91a05819c1fbc7c9c8f3216
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _table_ingest_path(root):
    base = Path(root) / "gen" / "table-ingest"
    flat = base / "table_ingest.py"
    if flat.is_file():
        return flat
    return base / "table_ingest" / "__init__.py"


def _real_table_ingest(root):
    path = _table_ingest_path(root)
    existing = sys.modules.get("table_ingest")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "table_ingest")


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os, shutil, sys",
        "log = " + repr(str(log)),
        "template = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(log, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(template):",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                p = s[5:].strip().strip('\"').strip(\"'\")",
        "                shutil.copyfile(template, p)",
        "                break",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_023_table_batches_from_table_ingest(tmp_path, monkeypatch):
    root = _tool_root()

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")
    duckdb_path = tmp_path / "out.duckdb"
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

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    ti = _real_table_ingest(root)
    orig_read_tables = ti.read_tables
    orig_table_batches = ti.table_batches
    read_calls = []
    batch_calls = []

    def wrapped_read_tables(sources, *args, **kwargs):
        sources = list(sources)
        read_calls.append(sources)
        return orig_read_tables(sources, *args, **kwargs)

    def wrapped_table_batches(entity_types, tables, *args, **kwargs):
        batch_calls.append((entity_types, tables))
        return orig_table_batches(entity_types, tables, *args, **kwargs)

    monkeypatch.setattr(ti, "read_tables", wrapped_read_tables)
    monkeypatch.setattr(ti, "table_batches", wrapped_table_batches)

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(root))

    assert rc == 0
    assert len(read_calls) == 1
    assert len(read_calls[0]) == 1
    assert field(read_calls[0][0], "source_id") == "sources/items.csv"
    assert len(batch_calls) == 1