# hotdocs-criterion: sha256:d477475517e90d88d9cc5513aa3359318528866abba2ffb5603aef0a03ecc94d
import hashlib
import importlib.util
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


def _gen_dir():
    for p in Path(table_ingest.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


def _fp_records():
    base = _gen_dir() / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _source(path, source_id, kind, media_type):
    fp = _fp_records()
    data = Path(path).read_bytes()
    return fp.Source(
        source_id=source_id,
        kind=kind,
        path=str(Path(path).resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type=media_type,
        meta={},
    )


def _replaced(ts):
    return [list(entry) for entry in field(ts, "replaced")]


def test_tree_lone_surrogate_replaced(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    p = src_dir / "people.json"
    text = '[{"id": 1, "name": "Zo' + "\\" + 'ud83d"}, {"id": 2, "name": "Bo"}]'
    p.write_bytes(text.encode("ascii"))
    assert b"\\ud83d" in p.read_bytes()
    source = _source(p, "sources/people.json", "tree", "application/json")

    ts = table_ingest.read_tables([source], repo_root=str(tmp_path))

    tables = field(ts, "tables")
    assert len(tables) == 1
    table = tables[0]
    columns = list(field(table, "columns"))
    i_id = columns.index("id")
    i_name = columns.index("name")
    rows = [[row[i_id], row[i_name]] for row in field(table, "rows")]
    assert rows == [["1", "Zo\ufffd"], ["2", "Bo"]]
    assert _replaced(ts) == [["sources/people.json", 1, "pointer /0/name"]]


def test_log_undecodable_byte_replaced(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    p = src_dir / "notes.log"
    p.write_bytes(b"2001-03-30 09:14:02 INFO caf\xc3\xa9 deal \xff approved\n")
    source = _source(p, "sources/notes.log", "log", "text/plain")

    ts = table_ingest.read_tables([source], repo_root=str(tmp_path))

    tables = field(ts, "tables")
    assert len(tables) >= 1
    table = tables[0]
    columns = list(field(table, "columns"))
    i_msg = columns.index("message")
    rows = field(table, "rows")
    assert rows[0][i_msg] == "caf\u00e9 deal \ufffd approved"
    assert _replaced(ts) == [["sources/notes.log", 1, "line 1, field message"]]


def test_clean_table_has_empty_replaced(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    p = src_dir / "desk.csv"
    p.write_bytes("id,name\n1,Zo\n".encode("utf-8"))
    source = _source(p, "sources/desk.csv", "table", "text/csv")

    ts = table_ingest.read_tables([source], repo_root=str(tmp_path))

    assert _replaced(ts) == []