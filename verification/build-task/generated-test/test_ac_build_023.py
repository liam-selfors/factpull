# hotdocs-criterion: sha256:8814a01f4980e211e3068e90b2ec1e6ba35c71cd6bd11e3c138c3e836d425bd5
import importlib.util
import json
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def _make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    finally:
        con.close()


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out" / "factpull.duckdb"
    duckdb_path.parent.mkdir(parents=True)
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
    (w / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")
    return w


def test_ac_build_023_table_ingest_read_tables_and_table_batches_used(tmp_path, monkeypatch):
    gen = _gen_dir()
    repo_root = str(gen.parent)

    script, _dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    _make_template(tmp_path)
    w = _make_workspace(tmp_path)

    ti_path = gen / "table-ingest" / "table_ingest.py"
    if not ti_path.is_file():
        ti_path = gen / "table-ingest" / "table_ingest" / "__init__.py"
    table_ingest = load_module(str(ti_path), "table_ingest")

    calls_log = tmp_path / "calls.log"
    original_read_tables = table_ingest.read_tables
    original_table_batches = table_ingest.table_batches

    def read_tables_wrapper(*args, **kwargs):
        sources = args[0] if args else kwargs.get("sources")
        ids = [field(s, "source_id") for s in sources]
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "read_tables", "source_ids": ids}) + "\n")
        return original_read_tables(*args, **kwargs)

    def table_batches_wrapper(*args, **kwargs):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "table_batches"}) + "\n")
        return original_table_batches(*args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", read_tables_wrapper)
    monkeypatch.setattr(table_ingest, "table_batches", table_batches_wrapper)

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    assert rc == 0

    entries = []
    if calls_log.exists():
        entries = [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines() if line.strip()]
    read_calls = [e for e in entries if e["fn"] == "read_tables"]
    batch_calls = [e for e in entries if e["fn"] == "table_batches"]

    assert len(read_calls) == 1, entries
    assert read_calls[0]["source_ids"] == ["sources/items.csv"]
    assert len(batch_calls) == 1, entries