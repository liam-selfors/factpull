# hotdocs-criterion: sha256:c3f8f48e2ff50ff3b6efe906ed3b25e54d6c60e4027533d470515ffb36141253
import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_workspace(tmp_path):
    workspace = tmp_path / "w"
    workspace.mkdir()
    url = "postgresql://app:" + "${" + "CRM_PW" + "}" + "@db/crm"
    text = (
        "[[connections]]\n"
        + "name = " + '"' + "crm" + '"' + "\n"
        + "url = " + '"' + url + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")
    return str(workspace)


def test_connection_url_substitutes_env_var(tmp_path):
    w = _write_workspace(tmp_path)
    config = fp_config.load_config(w, {"CRM_PW": "s3"})
    connections = field(config, "connections")
    assert len(connections) == 1
    conn = connections[0]
    assert field(conn, "url") == "postgresql://app:s3@db/crm"
    assert list(field(conn, "schemas")) == []


def test_connection_url_missing_env_var_raises(tmp_path):
    w = _write_workspace(tmp_path)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, {})
    message = str(excinfo.value)
    assert message.startswith("connections[0].url: ")
    assert "CRM_PW" in message