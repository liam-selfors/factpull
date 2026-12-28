# hotdocs-criterion: sha256:392252263f793d6de5147100f73d049b092d961b05e1092e1accba3a141f2252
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


def _fp_records():
    gen = next(p for p in Path(table_ingest.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def _source(path, source_id, kind, media_type):
    fp_records = _fp_records()
    data = Path(path).read_bytes()
    return fp_records.Source(
        source_id=source_id,
        kind=kind,
        path=str(Path(path).resolve()),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type=media_type,
        meta={},
    )


def _repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    return str(root)


def test_tables_read_in_source_id_order(tmp_path):
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    b = sources_dir / "b.csv"
    a = sources_dir / "a.csv"
    b.write_text("id,name\n1,Ann\n", encoding="utf-8")
    a.write_text("id,name\n1,Bob\n", encoding="utf-8")
    src_b = _source(b, "sources/b.csv", "table", "text/csv")
    src_a = _source(a, "sources/a.csv", "table", "text/csv")

    result = table_ingest.read_tables([src_b, src_a], repo_root=_repo_root(tmp_path))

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
    x = tmp_path / "sources" / "x"
    y = tmp_path / "sources" / "y"
    x.mkdir(parents=True)
    y.mkdir(parents=True)
    (x / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (y / "t.csv").write_text("id\n1\n", encoding="utf-8")
    src_x = _source(x / "t.csv", "sources/x/t.csv", "table", "text/csv")
    src_y = _source(y / "t.csv", "sources/y/t.csv", "table", "text/csv")

    result = table_ingest.read_tables([src_x, src_y], repo_root=_repo_root(tmp_path))

    names = [field(p, "name") for p in field(result, "profiles")]
    assert names == ["t", "t_2"]


def test_no_sources_gives_empty_result(tmp_path):
    result = table_ingest.read_tables([], repo_root=_repo_root(tmp_path))

    assert list(field(result, "profiles")) == []
    assert list(field(result, "inclusions")) == []
    assert list(field(result, "tables")) == []
    assert list(field(result, "where")) == []


def test_reader_error_propagates(tmp_path):
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    bad = sources_dir / "bad.json"
    bad.write_text("{\"a\": }", encoding="utf-8")
    src = _source(bad, "sources/bad.json", "tree", "application/json")

    with pytest.raises(Exception) as info:
        table_ingest.read_tables([src], repo_root=_repo_root(tmp_path))

    assert isinstance(info.value, tuple(table_ingest.READ_ERRORS))
    assert "TreeReadError" in [c.__name__ for c in table_ingest.READ_ERRORS]
    assert type(info.value).__name__ == "TreeReadError"