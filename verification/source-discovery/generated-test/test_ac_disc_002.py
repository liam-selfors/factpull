# hotdocs-criterion: sha256:e51b1ffabff0dd966dbec76cacd203b69e5102d0fcfcc369c36ce3b484607e9c
import hashlib
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_disc_002_discover_walks_skips_hidden_excludes_and_sorts(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub").mkdir(parents=True)
    (sources / ".git").mkdir(parents=True)

    (sources / "customers.csv").write_bytes(b"id\n1\n")
    (sources / "sub" / "memo.md").write_bytes(b"# Memo\n\nAcme Corp hired Jane Doe.\n")
    (sources / ".hidden.csv").write_bytes(b"a\n1\n")
    (sources / ".git" / "config.json").write_bytes(b"{}\n")
    (sources / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (sources / "skip.log").write_bytes(b"2026-01-01 INFO started\n")

    result = source_discovery.discover([str(sources)], ["*.log"], str(w))
    result = list(result)

    assert len(result) == 2
    ids = [field(s, "source_id") for s in result]
    assert ids == ["sources/customers.csv", "sources/sub/memo.md"]

    first = result[0]
    assert field(first, "kind") == "table"
    assert field(first, "media_type") == "text/csv"

    csv_path = sources / "customers.csv"
    got_path = field(first, "path")
    assert isinstance(got_path, str)
    assert os.path.isabs(got_path)
    assert got_path in {
        os.path.abspath(str(csv_path)),
        os.path.realpath(str(csv_path)),
    }

    assert field(first, "meta") == {}
    assert field(first, "content_hash") == hashlib.sha256(b"id\n1\n").hexdigest()