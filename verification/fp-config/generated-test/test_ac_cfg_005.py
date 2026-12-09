# hotdocs-criterion: sha256:1e305033e139a774d7b3a384cff23e5c589dedc0c87ad14d0c731af20864268c
import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_workspace(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    text = (
        "[[connections]]\n"
        + "name = "
        + '"crm"'
        + "\n"
        + "url = "
        + '"postgresql://${CRM_HOST}/crm"'
        + "\n"
    )
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")
    return str(workspace)


def test_connection_url_env_var_substituted(tmp_path):
    w = _write_workspace(tmp_path)
    environ = {"CRM_HOST": "db.internal"}

    config = fp_config.load_config(w, environ)

    connections = field(config, "connections")
    assert len(connections) == 1
    conn = connections[0]
    assert field(conn, "name") == "crm"
    assert field(conn, "url") == "postgresql://db.internal/crm"
    assert list(field(conn, "schemas")) == []


def test_connection_url_missing_env_var_raises(tmp_path):
    w = _write_workspace(tmp_path)
    environ = {}

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, environ)

    message = str(excinfo.value)
    assert message.startswith("connections[0].url: "), message
    assert "CRM_HOST" in message, message
    assert isinstance(excinfo.value, ValueError)