# hotdocs-criterion: sha256:8e1eb68d8094175bc793beef9894a9b4a5bfd98f5ef26e0834c5b202b8e80f37
import os

import pytest

import source_discovery


def test_discover_missing_path_raises_discovery_error_naming_path(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    missing = w / "missing"
    assert not os.path.exists(str(missing))

    with pytest.raises(source_discovery.DiscoveryError) as excinfo:
        source_discovery.discover([str(missing)], [], str(w))

    assert isinstance(excinfo.value, Exception)
    assert "missing" in str(excinfo.value)