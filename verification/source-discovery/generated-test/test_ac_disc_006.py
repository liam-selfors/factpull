# hotdocs-criterion: sha256:2c9710194ff8db64a289ee182f83595b32f7e624a9cc967cce134d4f858f93a4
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


def test_ac_disc_006_save_state_then_compare_reports_unchanged(tmp_path):
    hash_a = "1" * 64
    hash_b = "2" * 64
    sources = [
        make_source("b.csv", hash_b, tmp_path),
        make_source("a.csv", hash_a, tmp_path),
    ]

    run_dir = tmp_path / "run"
    assert not run_dir.exists()
    state_path = str(run_dir / "state.json")

    source_discovery.save_state(sources, state_path)

    assert os.path.isfile(state_path)
    with open(state_path, "rb") as f:
        text = f.read().decode("utf-8")
    expected = json.dumps({"a.csv": hash_a, "b.csv": hash_b}, indent=2, sort_keys=True) + "\n"
    assert text == expected

    result = source_discovery.compare(sources, state_path)

    assert list(field(result, "unchanged")) == ["a.csv", "b.csv"]
    assert list(field(result, "new")) == []
    assert list(field(result, "changed")) == []
    assert list(field(result, "removed")) == []