# hotdocs-criterion: sha256:2d66b94c22b82ccae63e8d03353be505ed4a81864fe1eeb2796a53bb78450a1c
import json
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_sources():
    return [
        source_discovery.Source(
            source_id="b.csv",
            kind="table",
            content_hash="2" * 64,
        ),
        source_discovery.Source(
            source_id="a.csv",
            kind="table",
            content_hash="1" * 64,
        ),
    ]


def test_ac_disc_006_save_state_then_compare_reports_unchanged(tmp_path):
    run_dir = tmp_path / "run"
    state_path = os.path.join(str(tmp_path), "run", "state.json")
    assert not run_dir.exists()

    sources = make_sources()

    result_of_save = source_discovery.save_state(sources, state_path)
    assert result_of_save is None

    assert os.path.isfile(state_path)
    with open(state_path, "rb") as handle:
        raw = handle.read()
    text = raw.decode("utf-8")

    expected = (
        json.dumps({"a.csv": "1" * 64, "b.csv": "2" * 64}, indent=2, sort_keys=True)
        + "\n"
    )
    assert text == expected

    result = source_discovery.compare(sources, state_path)

    assert list(field(result, "unchanged")) == ["a.csv", "b.csv"]
    assert list(field(result, "new")) == []
    assert list(field(result, "changed")) == []
    assert list(field(result, "removed")) == []