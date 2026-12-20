# hotdocs-criterion: sha256:5fcc22b8144b495b078c9969ed601b18aae563da9ee3300f706a5d5e969ec81f
import hashlib
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_ac_disc_002_discover_returns_recognized_visible_unexcluded_sources(tmp_path):
    w = tmp_path.resolve() / "w"
    w.mkdir()
    (w / "factpull.toml").write_bytes(b"")

    sources = w / "sources"
    write_bytes(sources / "customers.csv", b"id\n1\n")
    write_bytes(sources / "sub" / "memo.md", b"# Memo\n\nAcme Corp hired Jane Doe.\n")
    write_bytes(sources / ".hidden.csv", b"id\n2\n")
    write_bytes(sources / ".git" / "config.json", b"{}\n")
    write_bytes(sources / "image.png", b"\x89PNG\r\n\x1a\n")
    write_bytes(sources / "skip.log", b"line one\n")

    result = source_discovery.discover([str(sources)], ["*.log"], str(w))

    result = list(result)
    assert len(result) == 2

    ids = [field(s, "source_id") for s in result]
    assert ids == ["sources/customers.csv", "sources/sub/memo.md"]

    first = result[0]
    expected_path = str(sources / "customers.csv")
    assert field(first, "kind") == "table"
    assert field(first, "media_type") == "text/csv"
    assert os.path.isabs(field(first, "path"))
    assert field(first, "path") == expected_path
    assert field(first, "meta") == {}
    assert field(first, "content_hash") == hashlib.sha256(b"id\n1\n").hexdigest()