# hotdocs-criterion: sha256:ac75377ea5275a6044357d443b264768fa124f43a9d8d8d4fb2c12eb0994f429
import os

import pytest

import source_discovery


def test_discover_missing_path_raises_discovery_error_naming_path(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    missing = workspace / "missing"
    assert not os.path.exists(str(missing))

    with pytest.raises(source_discovery.DiscoveryError) as excinfo:
        source_discovery.discover([str(missing)], [], str(workspace))

    assert "missing" in str(excinfo.value)
    assert not os.path.exists(str(missing))