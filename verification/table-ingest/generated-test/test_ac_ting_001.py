# hotdocs-criterion: sha256:2a9adcaad89e157a47a5e0d7643a29219a2c51c9eff736ff64e0fe332e3f2ab8
import hashlib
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
    return next(
        p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_source(tmp_path, rel, kind, content, media_type):
    fp_records = load_dependency("fp-records")
    file_path = tmp_path / rel
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(content.encode("utf-8"))
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return fp_records.source_from_dict(
        {
            "source_id": rel,
            "kind": kind,
            "path": str(file_path),
            "content_hash": digest,
            "media_type": media_type,
            "meta": {},
        }
    )


def test_tables_read_in_source_id_order_and_profiled(tmp_path):
    src_b = make_source(tmp_path, "sources/b.csv", "table", "id,name\n1,Ann\n", "text/csv")
    src_a = make_source(tmp_path, "sources/a.csv", "table", "id,name\n1,Bob\n", "text/csv")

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


def test_repeated_profile_names_get_suffix(tmp_path):
    src_y = make_source(tmp_path, "sources/y/t.csv", "table", "id\n1\n", "text/csv")
    src_x = make_source(tmp_path, "sources/x/t.csv", "table", "id\n1\n", "text/csv")

    result = table_ingest.read_tables([src_y, src_x], repo_root=str(tmp_path))

    names = [field(p, "name") for p in field(result, "profiles")]
    assert names == ["t", "t_2"]


def test_no_sources_gives_empty_result(tmp_path):
    result = table_ingest.read_tables([], repo_root=str(tmp_path))

    assert list(field(result, "profiles")) == []
    assert list(field(result, "inclusions")) == []
    assert list(field(result, "tables")) == []
    assert list(field(result, "where")) == []


def test_reader_error_propagates(tmp_path):
    tree_reader = load_dependency("tree-reader")
    src = make_source(tmp_path, "sources/bad.json", "tree", '{"a": }', "application/json")

    with pytest.raises(table_ingest.READ_ERRORS):
        table_ingest.read_tables([src], repo_root=str(tmp_path))

    assert tree_reader.TreeReadError in table_ingest.READ_ERRORS