# hotdocs-criterion: sha256:7167482f20c825286257a3049f3085d27e28131809510298a2b024d74b8f8888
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
    assert result == os.path.abspath(str(w))


def test_find_workspace_raises_when_no_workspace_found(tmp_path):
    d = tmp_path / "nowhere"
    d.mkdir()
    start = os.path.abspath(str(d))

    # Precondition: neither the directory nor any parent holds factpull.toml.
    current = start
    while True:
        assert not os.path.isfile(os.path.join(current, "factpull.toml")), (
            "precondition failed: " + repr(current) + " holds factpull.toml"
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


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)