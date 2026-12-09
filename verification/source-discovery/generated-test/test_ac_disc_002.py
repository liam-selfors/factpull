# hotdocs-criterion: sha256:5bc11d87aa05319b1ff56e65946e7099f8f4064bc7b8afded0917296ca160ae5
import hashlib
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_disc_002_discover_walks_skips_hidden_unknown_and_excluded(tmp_path):
    w = os.path.realpath(str(tmp_path))
    sources = os.path.join(w, "sources")
    os.makedirs(os.path.join(sources, "sub"))
    os.makedirs(os.path.join(sources, ".git"))

    customers_path = os.path.join(sources, "customers.csv")
    with open(customers_path, "wb") as f:
        f.write(b"id\n1\n")
    with open(os.path.join(sources, "sub", "memo.md"), "wb") as f:
        f.write(b"# Memo\n\nAcme Corp hired Jane Doe.\n")
    with open(os.path.join(sources, ".hidden.csv"), "wb") as f:
        f.write(b"id\n2\n")
    with open(os.path.join(sources, ".git", "config.json"), "wb") as f:
        f.write(b"{}\n")
    with open(os.path.join(sources, "image.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
    with open(os.path.join(sources, "skip.log"), "wb") as f:
        f.write(b"2026-01-01 INFO started\n")

    result = source_discovery.discover([sources], ["*.log"], w)

    result = list(result)
    assert len(result) == 2
    ids = [field(s, "source_id") for s in result]
    assert ids == ["sources/customers.csv", "sources/sub/memo.md"]

    first = result[0]
    assert field(first, "kind") == "table"
    assert field(first, "media_type") == "text/csv"
    assert field(first, "path") == customers_path
    assert os.path.isabs(field(first, "path"))
    assert field(first, "meta") == {}
    assert field(first, "content_hash") == hashlib.sha256(b"id\n1\n").hexdigest()