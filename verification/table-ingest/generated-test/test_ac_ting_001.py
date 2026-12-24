# hotdocs-criterion: sha256:1197b5454ba7a24ecfd5acb8a893ddde2e79649581aa880b3752d0ef01f80235
import dataclasses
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


def _find_gen():
    candidates = []
    try:
        candidates.extend(Path(table_ingest.__file__).resolve().parents)
    except Exception:
        pass
    try:
        candidates.extend([Path.cwd().resolve()] + list(Path.cwd().resolve().parents))
    except Exception:
        pass
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            return p
    for p in candidates:
        g = p / "gen"
        if (g / "fp-records").is_dir():
            return g
    return None


def _dep_path(gen, slug):
    base = gen / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


@dataclasses.dataclass
class _FallbackSource:
    source_id: str
    kind: str
    path: str = None
    content_hash: str = None
    media_type: str = None
    meta: dict = dataclasses.field(default_factory=dict)


def _source_class():
    gen = _find_gen()
    if gen is not None:
        path, module_name = _dep_path(gen, "fp-records")
        if path is not None:
            existing = sys.modules.get(module_name)
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing.Source
                except OSError:
                    pass
            return load_module(str(path), module_name).Source
    return _FallbackSource


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _source(cls, source_id, kind, path, media_type):
    data = Path(path).read_bytes()
    return cls(
        source_id=source_id,
        kind=kind,
        path=str(path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type=media_type,
        meta={},
    )


def test_read_tables_order_and_names(tmp_path):
    Source = _source_class()
    root = str(tmp_path / "repo")
    Path(root).mkdir()

    b = _write(tmp_path / "sources" / "b.csv", "id,name\n1,Ann\n")
    a = _write(tmp_path / "sources" / "a.csv", "id,name\n1,Bob\n")
    src_b = _source(Source, "sources/b.csv", "table", b, "text/csv")
    src_a = _source(Source, "sources/a.csv", "table", a, "text/csv")

    ts = table_ingest.read_tables([src_b, src_a], repo_root=root)
    tables = field(ts, "tables")
    profiles = field(ts, "profiles")
    where = field(ts, "where")

    assert tables[0]["source_id"] == "sources/a.csv"
    assert tables[1]["source_id"] == "sources/b.csv"
    assert field(profiles[0], "name") == "a"
    assert tables[0]["entity"] == "a"
    assert field(profiles[1], "name") == "b"
    assert tables[1]["entity"] == "b"
    assert list(tables[0]["columns"]) == ["id", "name"]
    assert [list(r) for r in tables[0]["rows"]] == [["1", "Bob"]]
    assert len(where) == 2


def test_read_tables_unique_names(tmp_path):
    Source = _source_class()
    root = str(tmp_path / "repo")
    Path(root).mkdir()

    x = _write(tmp_path / "sources" / "x" / "t.csv", "id\n1\n")
    y = _write(tmp_path / "sources" / "y" / "t.csv", "id\n1\n")
    src_x = _source(Source, "sources/x/t.csv", "table", x, "text/csv")
    src_y = _source(Source, "sources/y/t.csv", "table", y, "text/csv")
    ts = table_ingest.read_tables([src_x, src_y], repo_root=root)
    names = [field(p, "name") for p in field(ts, "profiles")]
    assert names == ["t", "t_2"]


def test_read_tables_empty(tmp_path):
    root = str(tmp_path / "repo")
    Path(root).mkdir()
    ts = table_ingest.read_tables([], repo_root=root)
    assert list(field(ts, "profiles")) == []
    assert list(field(ts, "inclusions")) == []
    assert list(field(ts, "tables")) == []
    assert list(field(ts, "where")) == []


def test_read_tables_reader_error_propagates(tmp_path):
    Source = _source_class()
    root = str(tmp_path / "repo")
    Path(root).mkdir()

    bad = _write(tmp_path / "sources" / "bad.json", "{\"a\": }")
    src_bad = _source(Source, "sources/bad.json", "tree", bad, "application/json")
    read_errors = table_ingest.READ_ERRORS
    assert isinstance(read_errors, tuple)
    assert any(cls.__name__ == "TreeReadError" for cls in read_errors)
    with pytest.raises(read_errors) as info:
        table_ingest.read_tables([src_bad], repo_root=root)
    assert isinstance(info.value, read_errors)
    assert type(info.value).__name__ == "TreeReadError"