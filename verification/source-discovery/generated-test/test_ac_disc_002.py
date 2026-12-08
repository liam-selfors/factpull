# hotdocs-criterion: sha256:467362770c298bc7d2ad7b17dff7db48a714f21ffc6ada31547028a03bd05c89
import hashlib
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_ac_disc_002_discover_returns_recognized_visible_unexcluded_sources(tmp_path):
    # Resolve symlinks up front (e.g. /var -> /private/var on macOS) so the
    # absolute path the target reports is unambiguous.
    w = tmp_path.resolve()

    _write(w / "sources" / "customers.csv", b"id\n1\n")
    _write(w / "sources" / "sub" / "memo.md", b"# Memo\n\nAcme Corp hired Jane Doe.\n")
    _write(w / "sources" / ".hidden.csv", b"id\n2\n")
    _write(w / "sources" / ".git" / "config.json", b"{}\n")
    _write(w / "sources" / "image.png", b"\x89PNG\r\n\x1a\n")
    _write(w / "sources" / "skip.log", b"2026-01-01 INFO start\n")

    result = source_discovery.discover([str(w / "sources")], ["*.log"], str(w))

    result = list(result)
    assert len(result) == 2

    ids = [field(s, "source_id") for s in result]
    assert ids == ["sources/customers.csv", "sources/sub/memo.md"]

    first = result[0]
    assert field(first, "kind") == "table"
    assert field(first, "media_type") == "text/csv"

    expected_path = str(w / "sources" / "customers.csv")
    actual_path = field(first, "path")
    assert os.path.isabs(actual_path)
    assert actual_path == expected_path

    assert field(first, "meta") == {}
    assert field(first, "content_hash") == hashlib.sha256(b"id\n1\n").hexdigest()