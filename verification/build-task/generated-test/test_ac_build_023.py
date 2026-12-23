# hotdocs-criterion: sha256:bddfef97b9b1f4f22f6e8b1f4f31c165ddcc07b446d7227948af5049c0ec3b1c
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


def _dependency_path(repo_root, slug):
    module_name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(repo_root, slug):
    path, module_name = _dependency_path(repo_root, slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log_path = " + repr(log_path) + "\n"
        "template = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    with open('profiles.yml') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[5:].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_template(tmp_path):
    import duckdb

    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.items (id INTEGER, qty INTEGER)")
    finally:
        con.close()


def test_ac_build_023_build_reads_and_batches_through_table_ingest(tmp_path, monkeypatch):
    repo_root = str(_tool_root())

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "items.csv").write_bytes(b"id,qty\n1,5\n")

    _make_template(tmp_path)
    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    table_ingest = _load_dependency(repo_root, "table-ingest")
    assert sys.modules.get("table_ingest") is table_ingest

    read_calls = []
    batch_calls = []
    original_read_tables = table_ingest.read_tables
    original_table_batches = table_ingest.table_batches

    def wrapped_read_tables(*args, **kwargs):
        read_calls.append((args, dict(kwargs)))
        return original_read_tables(*args, **kwargs)

    def wrapped_table_batches(*args, **kwargs):
        batch_calls.append((args, dict(kwargs)))
        return original_table_batches(*args, **kwargs)

    monkeypatch.setattr(table_ingest, "read_tables", wrapped_read_tables)
    monkeypatch.setattr(table_ingest, "table_batches", wrapped_table_batches)

    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    assert code == 0

    assert len(read_calls) == 1
    args, kwargs = read_calls[0]
    sources = args[0] if args else kwargs["sources"]
    sources = list(sources)
    assert len(sources) == 1
    assert field(sources[0], "source_id") == "sources/items.csv"

    assert len(batch_calls) == 1