# hotdocs-criterion: sha256:eb0996a6e79f77bd8a3aa6865f3ee601dadf68262c90a98aa4fccd1ba9522f09
import json
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(source_id, content_hash, base_dir):
    return source_discovery.Source(
        source_id=source_id,
        kind="table",
        path=os.path.join(str(base_dir), source_id),
        content_hash=content_hash,
        media_type="text/csv",
        meta={},
    )


def make_sources(base_dir):
    return [
        make_source("a.csv", "1" * 64, base_dir),
        make_source("b.csv", "2" * 64, base_dir),
        make_source("c.csv", "3" * 64, base_dir),
    ]


def write_state(path, mapping):
    text = json.dumps(mapping, indent=2, sort_keys=True) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_compare_classifies_new_changed_unchanged_removed(tmp_path):
    sources = make_sources(tmp_path)
    state_path = tmp_path / "state" / "scan-state.json"
    state_path.parent.mkdir(parents=True)
    write_state(
        str(state_path),
        {"a.csv": "1" * 64, "b.csv": "9" * 64, "old.csv": "4" * 64},
    )

    result = source_discovery.compare(sources, str(state_path))

    assert list(field(result, "new")) == ["c.csv"]
    assert list(field(result, "changed")) == ["b.csv"]
    assert list(field(result, "unchanged")) == ["a.csv"]
    assert list(field(result, "removed")) == ["old.csv"]


def test_compare_missing_state_file_marks_all_new(tmp_path):
    sources = make_sources(tmp_path)
    state_path = tmp_path / "does-not-exist" / "scan-state.json"
    assert not state_path.exists()

    result = source_discovery.compare(sources, str(state_path))

    assert list(field(result, "new")) == ["a.csv", "b.csv", "c.csv"]
    assert list(field(result, "changed")) == []
    assert list(field(result, "unchanged")) == []
    assert list(field(result, "removed")) == []