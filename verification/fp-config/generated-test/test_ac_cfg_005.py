# hotdocs-criterion: sha256:c0ee39e37f0ee25a7ca64fd9feeb4a0a578c9179bf2f7ad869894f0a074e6d44
import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TOML_TEXT = (
    "[[connections]]\n"
    + "name = " + '"crm"' + "\n"
    + "url = " + '"postgresql://${CRM_HOST}/crm"' + "\n"
)


def write_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(TOML_TEXT, encoding="utf-8")
    return str(w)


def test_url_variable_substituted_from_environ(tmp_path):
    w = write_workspace(tmp_path)
    config = fp_config.load_config(w, {"CRM_HOST": "db.internal"})
    connections = field(config, "connections")
    assert len(connections) == 1
    conn = connections[0]
    assert field(conn, "url") == "postgresql://db.internal/crm"
    assert list(field(conn, "schemas")) == []


def test_missing_url_variable_raises_config_error(tmp_path):
    w = write_workspace(tmp_path)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, {})
    message = str(excinfo.value)
    assert message.startswith("connections[0].url: ")
    assert "CRM_HOST" in message


def test_missing_variable_not_read_from_os_environ(tmp_path, monkeypatch):
    monkeypatch.setenv("CRM_HOST", "from-os-environ")
    w = write_workspace(tmp_path)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, {})
    message = str(excinfo.value)
    assert message.startswith("connections[0].url: ")
    assert "CRM_HOST" in message