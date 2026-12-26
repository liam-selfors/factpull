# hotdocs-criterion: sha256:7d134adf56cecccd3a7f9b6cb86a44554862ed148a8b2a0a84815cac0fdcae2c
import importlib.util
import os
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
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _source(source_id, kind, path, media_type):
    fp = _fp_records()
    return fp.Source(
        source_id=source_id,
        kind=kind,
        path=str(path),
        content_hash="0" * 64,
        media_type=media_type,
        meta={},
    )


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_read_tables_order_names_and_contents(tmp_path):
    work = tmp_path / "work"
    _write(work / "b.csv", "id,name\n1,Ann\n")
    _write(work / "a.csv", "id,name\n1,Bob\n")
    src_b = _source("sources/b.csv", "table", work / "b.csv", "text/csv")
    src_a = _source("sources/a.csv", "table", work / "a.csv", "text/csv")

    result = table_ingest.read_tables([src_b, src_a], repo_root=str(tmp_path))

    tables = field(result, "tables")
    profiles = field(result, "profiles")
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


def test_read_tables_repeated_names_get_suffix(tmp_path):
    work = tmp_path / "work"
    _write(work / "x" / "t.csv", "id\n1\n")
    _write(work / "y" / "t.csv", "id\n1\n")
    src_x = _source("sources/x/t.csv", "table", work / "x" / "t.csv", "text/csv")
    src_y = _source("sources/y/t.csv", "table", work / "y" / "t.csv", "text/csv")

    result = table_ingest.read_tables([src_y, src_x], repo_root=str(tmp_path))

    names = [field(p, "name") for p in field(result, "profiles")]
    assert names == ["t", "t_2"]


def test_read_tables_empty(tmp_path):
    result = table_ingest.read_tables([], repo_root=str(tmp_path))
    assert list(field(result, "profiles")) == []
    assert list(field(result, "inclusions")) == []
    assert list(field(result, "tables")) == []
    assert list(field(result, "where")) == []


def test_read_tables_tree_error_propagates(tmp_path):
    work = tmp_path / "work"
    _write(work / "bad.json", "{\"a\": }")
    src = _source("sources/bad.json", "tree", work / "bad.json", "application/json")

    errors = table_ingest.READ_ERRORS
    assert isinstance(errors, tuple)
    assert any(e.__name__ == "TreeReadError" for e in errors)

    with pytest.raises(errors) as info:
        table_ingest.read_tables([src], repo_root=str(tmp_path))
    assert isinstance(info.value, errors)
    assert type(info.value).__name__ == "TreeReadError" or any(
        isinstance(info.value, e) and e.__name__ == "TreeReadError" for e in errors
    )