# hotdocs-criterion: sha256:a1f9d804c0c347f866d3e6c4b2c9c21fa46a2c3dcfd78bd00b03cd0d6cc2e9fa
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import table_ingest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fp_records():
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _make_source(tmp_path, rel, data, kind, media_type):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    fp = _fp_records()
    return fp.Source(
        source_id=rel,
        kind=kind,
        path=str(p.resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type=media_type,
        meta={},
    )


def _replaced(ts):
    return [list(entry) for entry in field(ts, "replaced")]


def test_tree_lone_surrogate_replaced(tmp_path):
    data = r'[{"id": 1, "name": "Zo\ud83d"}, {"id": 2, "name": "Bo"}]'.encode("ascii")
    assert b"\\ud83d" in data
    src = _make_source(tmp_path, "sources/people.json", data, "tree", "application/json")
    ts = table_ingest.read_tables([src], repo_root=str(tmp_path))
    tables = field(ts, "tables")
    assert len(tables) == 1
    table = tables[0]
    columns = list(field(table, "columns"))
    assert "id" in columns and "name" in columns
    i_id = columns.index("id")
    i_name = columns.index("name")
    rows = [[row[i_id], row[i_name]] for row in field(table, "rows")]
    assert rows == [["1", "Zo\ufffd"], ["2", "Bo"]]
    assert _replaced(ts) == [["sources/people.json", 1, "pointer /0/name"]]


def test_log_undecodable_byte_replaced(tmp_path):
    data = b"2001-03-30 09:14:02 INFO caf\xc3\xa9 deal \xff approved\n"
    src = _make_source(tmp_path, "sources/notes.log", data, "log", "text/plain")
    ts = table_ingest.read_tables([src], repo_root=str(tmp_path))
    tables = field(ts, "tables")
    assert len(tables) >= 1
    table = tables[0]
    columns = list(field(table, "columns"))
    assert "message" in columns
    i_msg = columns.index("message")
    rows = field(table, "rows")
    assert len(rows) >= 1
    assert rows[0][i_msg] == "caf\u00e9 deal \ufffd approved"
    assert _replaced(ts) == [["sources/notes.log", 1, "line 1, field message"]]


def test_clean_table_has_empty_replaced(tmp_path):
    data = "id,name\n1,Zo\n".encode("utf-8")
    src = _make_source(tmp_path, "sources/desk.csv", data, "table", "text/csv")
    ts = table_ingest.read_tables([src], repo_root=str(tmp_path))
    assert _replaced(ts) == []