# hotdocs-criterion: sha256:57898672fd73bddeccfd6c80c55a31b702d933fd4cf9a3fac7b9e838c8ab7e66
"""AC-DISC-004: discover raises DiscoveryError naming a path that does not exist.

Covers: R-DISC-003
"""

import os

import pytest

import source_discovery


def _make_workspace(tmp_path):
    # The workspace's own path must not contain the word the assertion looks
    # for, so the check on the error message is not satisfied by accident.
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    assert "missing" not in str(w)
    assert not os.path.exists(str(w / "missing"))
    return w


def test_ac_disc_004_nonexistent_path_raises_discovery_error(tmp_path):
    w = _make_workspace(tmp_path)
    absent = str(w / "missing")

    with pytest.raises(source_discovery.DiscoveryError) as excinfo:
        source_discovery.discover([absent], [], str(w))

    assert "missing" in str(excinfo.value)


def test_ac_disc_004_discovery_error_is_an_exception_class():
    assert isinstance(source_discovery.DiscoveryError, type)
    assert issubclass(source_discovery.DiscoveryError, Exception)


def test_ac_disc_004_nonexistent_path_is_not_created(tmp_path):
    w = _make_workspace(tmp_path)
    absent = str(w / "missing")

    with pytest.raises(source_discovery.DiscoveryError):
        source_discovery.discover([absent], [], str(w))

    assert not os.path.exists(absent)