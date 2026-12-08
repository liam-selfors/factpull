# hotdocs-criterion: sha256:69c738635f2d036ca39d1dddcbc15dd8a4c807bc4afd15db533767b5a873903b
import os
from pathlib import Path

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
    assert os.path.realpath(result) == os.path.realpath(str(w))


def test_find_workspace_raises_when_no_workspace_found(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()

    resolved = Path(os.path.realpath(str(d)))
    for candidate in [d, resolved] + list(d.parents) + list(resolved.parents):
        assert not (candidate / "factpull.toml").exists(), (
            "precondition failed: " + repr(str(candidate)) + " holds factpull.toml"
        )

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.find_workspace(str(d))

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: ")
    assert "no workspace" in message
    assert isinstance(excinfo.value, ValueError)