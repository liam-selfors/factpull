# hotdocs-criterion: sha256:e68eb83b508946b41c7ec93cc05c38060228b712d85d4822c91129b10aaa62ff
"""AC-DISC-004: discover raises DiscoveryError naming a path that does not exist.

Covers: R-DISC-003
"""

import os

import pytest

import source_discovery


def test_discover_raises_discovery_error_for_missing_path(tmp_path):
    # Given a workspace w with no directory named "missing"
    workspace = tmp_path / "w"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    missing = os.path.join(str(workspace), "missing")
    assert not os.path.exists(missing)

    # When discover([w/missing], [], w) is called
    # Then it raises DiscoveryError whose message contains "missing"
    with pytest.raises(source_discovery.DiscoveryError) as excinfo:
        source_discovery.discover([missing], [], str(workspace))

    assert "missing" in str(excinfo.value)


def test_discovery_error_is_an_exception():
    assert issubclass(source_discovery.DiscoveryError, Exception)