# hotdocs-criterion: sha256:9b417371a7ae34429026f5af664df51f0983b4bedc9cb208d233c69a821f274b
"""AC-DISC-003: overlapping paths yield no duplicates, and a file outside the
workspace gets its absolute path with "/" separators as its source id."""

import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_disc_003_overlap_deduplicated_and_outside_file_has_absolute_id(tmp_path_factory):
    # Resolve symlinks so "absolute path" is unambiguous (e.g. /var -> /private/var).
    w = os.path.realpath(str(tmp_path_factory.mktemp("workspace")))
    o = os.path.realpath(str(tmp_path_factory.mktemp("outside")))

    # Given a workspace w with w/sources/a.csv
    with open(os.path.join(w, "factpull.toml"), "wb") as f:
        f.write(b"")
    sources_dir = os.path.join(w, "sources")
    os.makedirs(sources_dir)
    a_path = os.path.join(sources_dir, "a.csv")
    with open(a_path, "wb") as f:
        f.write(b"id,name\n1,alpha\n")

    # and a second temporary directory o, outside w, holding o/b.txt
    b_path = os.path.join(o, "b.txt")
    with open(b_path, "wb") as f:
        f.write(b"hello outside\n")

    # Sanity: o really is outside w.
    assert not (o + os.sep).startswith(w + os.sep)
    assert not (w + os.sep).startswith(o + os.sep)

    # When
    result = source_discovery.discover([sources_dir, a_path, b_path], [], w)

    # Then
    expected_outside_id = os.path.abspath(b_path).replace(os.sep, "/")
    ids = [field(s, "source_id") for s in result]

    assert len(result) == 2, ids
    assert ids.count("sources/a.csv") == 1, ids
    assert ids.count(expected_outside_id) == 1, ids
    assert sorted(ids) == sorted(["sources/a.csv", expected_outside_id])