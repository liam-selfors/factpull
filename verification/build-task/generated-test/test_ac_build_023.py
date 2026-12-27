# hotdocs-criterion: sha256:97d6a5a6d4d5f68e534f90ec017899916569631215da63b7cf4f8ab36b785852
import importlib.util
import os
import stat
import sys
import types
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
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log, template


def test_ac_build_023_table_batches_from_table_ingest(tmp_path, monkeypatch):
    import duckdb

    tool_root = _tool_root()
    monkeypatch.chdir(str(tool_root))

    script, log, template = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    finally:
        con.close()

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "items.csv").write_text("id,qty\n1,5\n", encoding="utf-8")
    duckdb_path = str(w / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Load the real table-ingest module as dependency loading does, kept in sys.modules.
    base = tool_root / "gen" / "table-ingest"
    path = base / "table_ingest.py"
    if not path.is_file():
        path = base / "table_ingest" / "__init__.py"
    monkeypatch.setitem(sys.modules, "table_ingest", types.ModuleType("table_ingest_placeholder"))
    table_ingest = load_module(str(path.resolve()), "table_ingest")

    read_calls = []
    batch_calls = []
    orig_read = table_ingest.read_tables
    orig_batches = table_ingest.table_batches

    def wrapped_read_tables(*args, **kwargs):
        read_calls.append((args, kwargs))
        return orig_read(*args, **kwargs)

    def wrapped_table_batches(*args, **kwargs):
        batch_calls.append((args, kwargs))
        return orig_batches(*args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", wrapped_read_tables)
    monkeypatch.setattr(table_ingest, "table_batches", wrapped_table_batches)

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(tool_root))

    assert rc == 0
    assert len(read_calls) == 1
    args, kwargs = read_calls[0]
    sources = args[0] if args else kwargs["sources"]
    sources = list(sources)
    assert len(sources) == 1
    assert field(sources[0], "source_id") == "sources/items.csv"
    assert len(batch_calls) == 1