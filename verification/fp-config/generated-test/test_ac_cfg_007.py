# hotdocs-criterion: sha256:c8bcfa2fed06802e4ef29f26d45071bfe8737a09fe9a77d9f41d0b344e87ec7c
import os

import pytest

import fp_config


def _dirs_upward(start):
    current = os.path.abspath(start)
    while True:
        yield current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent


def test_find_workspace_returns_nearest_ancestor_with_factpull_toml(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    start = w / "a" / "b"
    start.mkdir(parents=True)
    assert list(start.iterdir()) == []

    result = fp_config.find_workspace(str(start))

    assert result == os.path.abspath(str(w))
    assert os.path.isabs(result)


def test_find_workspace_raises_when_no_workspace_found(tmp_path):
    d = tmp_path / "nowhere"
    d.mkdir()

    for candidate in _dirs_upward(str(d)):
        assert not os.path.isfile(os.path.join(candidate, "factpull.toml")), (
            "precondition failed: factpull.toml found at " + repr(candidate)
        )

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.find_workspace(str(d))

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: ")
    assert "no workspace" in message
    assert isinstance(excinfo.value, ValueError)