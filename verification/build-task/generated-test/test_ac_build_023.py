# hotdocs-criterion: sha256:2701c43310ca363aebbf73ded041b2744ee2ff79c847305a776953f3d5f45222
"""AC-BUILD-023: the build reads its tables and builds its table batches
through the real table-ingest module, the one dependency loading gives.

Covers: R-BUILD-002
"""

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


def _dependency_path(repo_root, slug, module_name):
    """The file dependency loading resolves for `slug` with `repo_root`."""
    local = Path(repo_root) / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen.parent / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat.resolve()
    return (base / module_name / "__init__.py").resolve()


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt.py"
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "template = " + repr(str(template)) + "\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_023_real_table_ingest_reads_and_batches_once(tmp_path, monkeypatch):
    import duckdb

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    monkeypatch.chdir(run_dir)

    # Workspace with factpull.toml defaults, provider "none", duckdb_path in tmp_path.
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")

    # Template DuckDB file with main.items (id INTEGER, qty INTEGER).
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # The real table-ingest module, loaded as dependency loading states and
    # kept in sys.modules, so the build reuses this very module.
    ti_path = _dependency_path(os.getcwd(), "table-ingest", "table_ingest")
    monkeypatch.setitem(sys.modules, "table_ingest", None)
    table_ingest = load_module(str(ti_path), "table_ingest")

    read_calls = []
    batch_calls = []
    orig_read_tables = table_ingest.read_tables
    orig_table_batches = table_ingest.table_batches

    def read_tables_wrapper(sources, *args, **kwargs):
        sources = list(sources)
        read_calls.append([field(s, "source_id") for s in sources])
        return orig_read_tables(sources, *args, **kwargs)

    def table_batches_wrapper(entity_types, tables, *args, **kwargs):
        batch_calls.append(1)
        return orig_table_batches(entity_types, tables, *args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", read_tables_wrapper)
    monkeypatch.setattr(table_ingest, "table_batches", table_batches_wrapper)

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert read_calls == [["sources/items.csv"]]
    assert len(batch_calls) == 1