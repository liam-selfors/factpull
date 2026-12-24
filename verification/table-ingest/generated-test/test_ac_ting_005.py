# hotdocs-criterion: sha256:41df0b4ad41ab4a9e60401efec37daaa5e85cb3bd5e2272af3c141353beef7e2
import hashlib
import importlib.util
import sys
from pathlib import Path

import table_ingest


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fp_records():
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _make_source(tmp_path, rel, data, kind):
    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    fp_records = _fp_records()
    return fp_records.Source(
        source_id=rel,
        kind=kind,
        path=str(target.resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
    )


def _replaced_as_lists(result):
    return [list(entry) for entry in field(result, "replaced")]


def test_tree_lone_surrogate_from_json_escape_is_replaced(tmp_path):
    text = '[{"id": 1, "name": "Zo' + "\\" + 'ud83d"}, {"id": 2, "name": "Bo"}]'
    data = text.encode("ascii")
    # the escape is the six characters backslash, u, d, 8, 3, d
    assert b"\\ud83d" in data
    source = _make_source(tmp_path, "sources/people.json", data, "tree")

    result = table_ingest.read_tables([source], repo_root=str(tmp_path))

    tables = field(result, "tables")
    assert len(tables) == 1
    table = tables[0]
    columns = list(field(table, "columns"))
    rows = field(table, "rows")
    id_index = columns.index("id")
    name_index = columns.index("name")
    picked = [[row[id_index], row[name_index]] for row in rows]
    assert picked == [["1", "Zo\ufffd"], ["2", "Bo"]]

    assert _replaced_as_lists(result) == [["sources/people.json", 1, "pointer /0/name"]]


def test_log_undecodable_byte_is_replaced(tmp_path):
    data = b"2001-03-30 09:14:02 INFO caf\xc3\xa9 deal \xff approved\n"
    source = _make_source(tmp_path, "sources/notes.log", data, "log")

    result = table_ingest.read_tables([source], repo_root=str(tmp_path))

    tables = field(result, "tables")
    assert len(tables) >= 1
    table = tables[0]
    columns = list(field(table, "columns"))
    rows = field(table, "rows")
    message_index = columns.index("message")
    assert rows[0][message_index] == "caf\u00e9 deal \ufffd approved"

    assert _replaced_as_lists(result) == [["sources/notes.log", 1, "line 1, field message"]]


def test_table_without_surrogate_has_empty_replaced(tmp_path):
    data = "id,name\n1,Zo\n".encode("utf-8")
    source = _make_source(tmp_path, "sources/desk.csv", data, "table")

    result = table_ingest.read_tables([source], repo_root=str(tmp_path))

    assert _replaced_as_lists(result) == []