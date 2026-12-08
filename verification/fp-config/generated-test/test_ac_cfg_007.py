# hotdocs-criterion: sha256:410534de5c24d4f776ae9b213137752d9ff29b8e9fcf92e950a0d72b53e6a058
"""AC-CFG-007: find_workspace locates the nearest factpull.toml upward, or raises."""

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

    result = fp_config.find_workspace(str(start))

    assert isinstance(result, str)
    assert os.path.isabs(result)
    expected = os.path.abspath(str(w))
    assert (
        result == expected
        or os.path.realpath(result) == os.path.realpath(expected)
    )
    assert os.path.samefile(result, expected)


def test_find_workspace_raises_when_no_workspace_found(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()

    current = os.path.abspath(str(d))
    while True:
        assert not os.path.exists(os.path.join(current, "factpull.toml")), (
            "precondition failed: " + repr(current) + " holds factpull.toml"
        )
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.find_workspace(str(d))

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: ")
    assert "no workspace" in message
    assert isinstance(excinfo.value, ValueError)