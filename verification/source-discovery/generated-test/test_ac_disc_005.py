# hotdocs-criterion: sha256:bf8b74dc70869b553b5457e882a7df915f23e31913ee3503d5da60eebfa156db
"""AC-DISC-005: compare classifies sources as new, changed, unchanged and removed."""

import json

import source_discovery


HASH_A = "1" * 64
HASH_B = "2" * 64
HASH_C = "3" * 64


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(source_id, content_hash):
    return source_discovery.Source(
        source_id=source_id,
        kind="table",
        path="/work/acme/" + source_id,
        content_hash=content_hash,
        media_type="text/csv",
        meta={},
    )


def make_sources():
    return [
        make_source("a.csv", HASH_A),
        make_source("b.csv", HASH_B),
        make_source("c.csv", HASH_C),
    ]


def write_state(path, mapping):
    text = json.dumps(mapping, indent=2, sort_keys=True) + "\n"
    path.write_bytes(text.encode("utf-8"))


def test_compare_classifies_new_changed_unchanged_removed(tmp_path):
    state_path = tmp_path / "state.json"
    write_state(
        state_path,
        {
            "a.csv": HASH_A,
            "b.csv": "9" * 64,
            "old.csv": "4" * 64,
        },
    )

    result = source_discovery.compare(make_sources(), str(state_path))

    assert list(field(result, "new")) == ["c.csv"]
    assert list(field(result, "changed")) == ["b.csv"]
    assert list(field(result, "unchanged")) == ["a.csv"]
    assert list(field(result, "removed")) == ["old.csv"]


def test_compare_result_is_independent_of_source_order(tmp_path):
    state_path = tmp_path / "state.json"
    write_state(
        state_path,
        {
            "a.csv": HASH_A,
            "b.csv": "9" * 64,
            "old.csv": "4" * 64,
        },
    )

    result = source_discovery.compare(list(reversed(make_sources())), str(state_path))

    assert list(field(result, "new")) == ["c.csv"]
    assert list(field(result, "changed")) == ["b.csv"]
    assert list(field(result, "unchanged")) == ["a.csv"]
    assert list(field(result, "removed")) == ["old.csv"]


def test_compare_with_missing_state_file_reports_all_new(tmp_path):
    state_path = tmp_path / "missing" / "state.json"
    assert not state_path.exists()

    # Sources passed in reverse order: the result lists must still be sorted.
    result = source_discovery.compare(list(reversed(make_sources())), str(state_path))

    assert list(field(result, "new")) == ["a.csv", "b.csv", "c.csv"]
    assert list(field(result, "changed")) == []
    assert list(field(result, "unchanged")) == []
    assert list(field(result, "removed")) == []