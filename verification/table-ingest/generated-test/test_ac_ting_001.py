# hotdocs-criterion: sha256:cb7915f93d729936611853c899b9071e1e656249321b8fef11548cb8bedfce8e
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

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
    return next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")


def _fp_records():
    base = _gen_dir() / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _make_source(workspace, rel, kind, content, media_type):
    p = workspace / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    fp = _fp_records()
    return fp.Source(
        source_id=rel,
        kind=kind,
        path=str(p.resolve()),
        content_hash=hashlib.sha256(p.read_bytes()).hexdigest(),
        media_type=media_type,
        meta={},
    )


@pytest.fixture
def repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    return str(root)


def test_reads_tables_in_source_id_order(tmp_path, repo_root):
    ws = tmp_path / "ws"
    ws.mkdir()
    src_b = _make_source(ws, "sources/b.csv", "table", "id,name\n1,Ann\n", "text/csv")
    src_a = _make_source(ws, "sources/a.csv", "table", "id,name\n1,Bob\n", "text/csv")

    result = table_ingest.read_tables([src_b, src_a], repo_root=repo_root)

    profiles = field(result, "profiles")
    tables = field(result, "tables")
    where = field(result, "where")

    assert field(tables[0], "source_id") == "sources/a.csv"
    assert field(tables[1], "source_id") == "sources/b.csv"
    assert field(profiles[0], "name") == "a"
    assert field(tables[0], "entity") == "a"
    assert field(profiles[1], "name") == "b"
    assert field(tables[1], "entity") == "b"
    assert list(field(tables[0], "columns")) == ["id", "name"]
    assert [list(r) for r in field(tables[0], "rows")] == [["1", "Bob"]]
    assert len(where) == 2


def test_repeated_profile_names_get_suffix(tmp_path, repo_root):
    ws = tmp_path / "ws"
    ws.mkdir()
    src_y = _make_source(ws, "sources/y/t.csv", "table", "id\n1\n", "text/csv")
    src_x = _make_source(ws, "sources/x/t.csv", "table", "id\n1\n", "text/csv")

    result = table_ingest.read_tables([src_y, src_x], repo_root=repo_root)

    names = [field(p, "name") for p in field(result, "profiles")]
    assert names == ["t", "t_2"]


def test_no_sources_gives_empty_result(repo_root):
    result = table_ingest.read_tables([], repo_root=repo_root)

    assert list(field(result, "profiles")) == []
    assert list(field(result, "inclusions")) == []
    assert list(field(result, "tables")) == []
    assert list(field(result, "where")) == []


def test_reader_error_propagates(tmp_path, repo_root):
    ws = tmp_path / "ws"
    ws.mkdir()
    src = _make_source(ws, "sources/bad.json", "tree", "{\"a\": }", "application/json")

    errors = table_ingest.READ_ERRORS
    assert isinstance(errors, tuple)
    assert any(c.__name__ == "TreeReadError" for c in errors)

    with pytest.raises(errors) as info:
        table_ingest.read_tables([src], repo_root=repo_root)
    assert isinstance(info.value, errors)