# hotdocs-criterion: sha256:c981d769759e9b69460c10bb2dcc634e9029e4933d9fd05812bcda3ae8cbd491
import json
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_sources(tmp_path):
    specs = [("a.csv", "1" * 64), ("b.csv", "2" * 64), ("c.csv", "3" * 64)]
    sources = []
    for source_id, content_hash in specs:
        sources.append(
            source_discovery.Source(
                source_id=source_id,
                kind="table",
                path=str(tmp_path / source_id),
                content_hash=content_hash,
                media_type="text/csv",
                meta={},
            )
        )
    return sources


def write_state(path, mapping):
    text = json.dumps(mapping, indent=2, sort_keys=True) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_compare_classifies_new_changed_unchanged_removed(tmp_path):
    sources = make_sources(tmp_path)
    state_path = tmp_path / "state" / "scan.json"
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
    state_path = tmp_path / "does-not-exist" / "scan.json"
    assert not os.path.exists(str(state_path))

    result = source_discovery.compare(sources, str(state_path))

    assert list(field(result, "new")) == ["a.csv", "b.csv", "c.csv"]
    assert list(field(result, "changed")) == []
    assert list(field(result, "unchanged")) == []
    assert list(field(result, "removed")) == []