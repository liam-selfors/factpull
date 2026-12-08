# hotdocs-criterion: sha256:fb2e7e88c828ee7ec34ef2dfe0003e2bd38b2539394d9b917784825478c28b61
import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_workspace(tmp_path):
    text = (
        "[[connections]]\n"
        + "name = \"crm\"\n"
        + "url = \"postgresql://" + "$" + "{CRM_HOST}/crm\"\n"
    )
    (tmp_path / "factpull.toml").write_text(text, encoding="utf-8")
    return str(tmp_path)


def test_connection_url_env_substituted(tmp_path):
    w = _write_workspace(tmp_path)
    cfg = fp_config.load_config(w, {"CRM_HOST": "db.internal"})
    connections = field(cfg, "connections")
    assert len(connections) == 1
    conn = connections[0]
    assert field(conn, "url") == "postgresql://db.internal/crm"
    assert list(field(conn, "schemas")) == []


def test_connection_url_missing_env_raises(tmp_path):
    w = _write_workspace(tmp_path)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(w, {})
    message = str(excinfo.value)
    assert message.startswith("connections[0].url: ")
    assert "CRM_HOST" in message