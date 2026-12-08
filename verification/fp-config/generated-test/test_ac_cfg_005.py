# hotdocs-criterion: sha256:9c02f66b7d377aa78a27cd51d7eeda2d2657a075b080fa01012f6b965657cd63
"""AC-CFG-005: ${NAME} substitution in a connection url (covers R-CFG-003)."""

import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_workspace(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    url = "postgresql://" + "$" + "{CRM_HOST}" + "/crm"
    text = (
        "[[connections]]\n"
        + "name = " + '"' + "crm" + '"' + "\n"
        + "url = " + '"' + url + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")
    return str(workspace)


def test_connection_url_env_var_is_substituted(tmp_path):
    w = write_workspace(tmp_path)
    environ = {"CRM_HOST": "db.internal"}

    config = fp_config.load_config(w, environ)

    connections = field(config, "connections")
    assert len(connections) == 1
    conn = connections[0]
    assert field(conn, "url") == "postgresql://db.internal/crm"
    assert field(conn, "schemas") == []


def test_connection_url_missing_env_var_raises(tmp_path):
    w = write_workspace(tmp_path)
    environ = {}

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, environ)

    message = str(excinfo.value)
    assert message.startswith("connections[0].url: "), message
    assert "CRM_HOST" in message, message