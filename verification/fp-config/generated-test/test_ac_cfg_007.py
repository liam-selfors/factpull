# hotdocs-criterion: sha256:6d8c6a880ae6c39c9cf32c58b12203cf923bacdb03fef839d8dc47a27928438b
import os

import pytest

import fp_config


def test_find_workspace_returns_nearest_ancestor_with_factpull_toml(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    start = w / "a" / "b"
    start.mkdir(parents=True)
    assert list(start.iterdir()) == []
    assert not (w / "a" / "factpull.toml").exists()

    result = fp_config.find_workspace(str(start))

    assert isinstance(result, str)
    assert os.path.isabs(result)
    assert os.path.normpath(result) == os.path.normpath(os.path.abspath(str(w)))


def test_find_workspace_raises_when_no_workspace_found(tmp_path):
    d = tmp_path / "nowhere"
    d.mkdir()
    start = os.path.abspath(str(d))

    # Precondition: neither the directory nor any parent holds factpull.toml.
    current = start
    while True:
        assert not os.path.exists(os.path.join(current, "factpull.toml")), (
            "precondition failed: " + repr(os.path.join(current, "factpull.toml")) + " exists"
        )
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.find_workspace(start)

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: ")
    assert "no workspace" in message
    assert isinstance(excinfo.value, ValueError)