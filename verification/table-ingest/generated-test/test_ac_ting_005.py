# hotdocs-criterion: sha256:3259232d144f91a73b7b648a018d35bb28b873ccdd282d85882f98d963a022cb
import dataclasses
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


def _gen_dirs():
    found = []
    try:
        here = Path(table_ingest.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                found.append(p)
                break
    except Exception:
        pass
    found.append(Path.cwd() / "gen")
    return found


def _fp_records_path():
    for gen in _gen_dirs():
        base = gen / "fp-records"
        flat = base / "fp_records.py"
        if flat.is_file():
            return flat.resolve()
        pkg = base / "fp_records" / "__init__.py"
        if pkg.is_file():
            return pkg.resolve()
    return None


@dataclasses.dataclass
class _FallbackSource:
    source_id: str
    kind: str
    content_hash: str
    path: object = None
    media_type: object = None
    meta: dict = dataclasses.field(default_factory=dict)


def _source_class():
    path = _fp_records_path()
    if path is None:
        return _FallbackSource
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path:
            return existing.Source
    return load_module(str(path), "fp_records").Source


def _make_source(root, rel, data, kind, media_type):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    Source = _source_class()
    return Source(
        source_id=rel,
        kind=kind,
        path=str(path.resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type=media_type,
        meta={},
    )


def _norm_replaced(replaced):
    return [list(entry) for entry in replaced]


def test_tree_lone_surrogate_from_json_escape_replaced(tmp_path):
    data = b'[{"id": 1, "name": "Zo\\ud83d"}, {"id": 2, "name": "Bo"}]'
    assert b"\\ud83d" in data
    src = _make_source(tmp_path, "sources/people.json", data, "tree", "application/json")

    result = table_ingest.read_tables([src], repo_root=str(tmp_path))

    tables = field(result, "tables")
    assert len(tables) == 1
    table = tables[0]
    columns = list(field(table, "columns"))
    rows = field(table, "rows")
    i_id = columns.index("id")
    i_name = columns.index("name")
    projected = [[row[i_id], row[i_name]] for row in rows]
    assert projected == [["1", "Zo\ufffd"], ["2", "Bo"]]

    assert _norm_replaced(field(result, "replaced")) == [
        ["sources/people.json", 1, "pointer /0/name"]
    ]


def test_log_undecodable_byte_replaced(tmp_path):
    data = b"2001-03-30 09:14:02 INFO deal \xff approved\n"
    src = _make_source(tmp_path, "sources/notes.log", data, "log", "text/plain")

    result = table_ingest.read_tables([src], repo_root=str(tmp_path))

    tables = field(result, "tables")
    assert len(tables) >= 1
    first = tables[0]
    columns = list(field(first, "columns"))
    rows = field(first, "rows")
    assert len(rows) >= 1
    i_msg = columns.index("message")
    assert rows[0][i_msg] == "deal \ufffd approved"

    assert _norm_replaced(field(result, "replaced")) == [
        ["sources/notes.log", 1, "line 1, field message"]
    ]


def test_clean_table_has_empty_replaced(tmp_path):
    data = "id,name\n1,Zo\n".encode("utf-8")
    src = _make_source(tmp_path, "sources/desk.csv", data, "table", "text/csv")

    result = table_ingest.read_tables([src], repo_root=str(tmp_path))

    assert _norm_replaced(field(result, "replaced")) == []