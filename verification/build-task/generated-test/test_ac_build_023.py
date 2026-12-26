# hotdocs-criterion: sha256:5864676e18e9a77fa301fed5c037d4cce0db7ab523a06cf196ae7e0802c8270a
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_ac_build_023(tmp_path, monkeypatch):
    root = _tool_root()

    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")

    # Template DuckDB with main.items
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    con.close()

    script, _dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(str(root))

    # Real table-ingest, loaded as dependency loading states, kept in sys.modules
    ti_path = root / "gen" / "table-ingest" / "table_ingest.py"
    if not ti_path.is_file():
        ti_path = root / "gen" / "table-ingest" / "table_ingest" / "__init__.py"
    monkeypatch.delitem(sys.modules, "table_ingest", raising=False)
    table_ingest = load_module(str(ti_path), "table_ingest")

    calls_log = tmp_path / "calls.log"
    orig_read_tables = table_ingest.read_tables
    orig_table_batches = table_ingest.table_batches

    def wrapped_read_tables(*args, **kwargs):
        sources = args[0] if args else kwargs.get("sources")
        ids = [field(s, "source_id") for s in list(sources)]
        with open(calls_log, "a", encoding="utf-8") as fh:
            fh.write("read_tables\t" + "|".join(ids) + "\t" + str(len(ids)) + "\n")
        return orig_read_tables(*args, **kwargs)

    def wrapped_table_batches(*args, **kwargs):
        with open(calls_log, "a", encoding="utf-8") as fh:
            fh.write("table_batches\n")
        return orig_table_batches(*args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", wrapped_read_tables)
    monkeypatch.setattr(table_ingest, "table_batches", wrapped_table_batches)

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(root))
    assert rc == 0

    lines = calls_log.read_text(encoding="utf-8").splitlines() if calls_log.exists() else []
    read_calls = [l for l in lines if l.startswith("read_tables\t")]
    batch_calls = [l for l in lines if l == "table_batches"]

    assert len(read_calls) == 1, lines
    parts = read_calls[0].split("\t")
    assert parts[2] == "1", read_calls[0]
    assert parts[1] == "sources/items.csv", read_calls[0]
    assert len(batch_calls) == 1, lines