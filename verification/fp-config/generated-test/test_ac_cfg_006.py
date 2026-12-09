# hotdocs-criterion: sha256:4ae105654fceb8fb2db2d0f2b31ecd55a770728871a065dafa4ccebdfac943a2
import pytest

import fp_config


def _write_toml(tmp_path, text):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(text, encoding="utf-8")
    return str(ws)


def _conn(name, url):
    return "[[connections]]\n" + "name = " + _q(name) + "\n" + "url = " + _q(url) + "\n\n"


def _q(value):
    # TOML basic string; the values used here contain no quotes or backslashes.
    return '"' + value + '"'


def test_duplicate_connection_name_rejected(tmp_path):
    text = _conn("crm", "duckdb:///a.duckdb") + _conn("crm", "sqlite:///b.db")
    ws = _write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(ws, environ={})
    assert str(excinfo.value).startswith("connections[1].name: ")


def test_uppercase_connection_name_rejected(tmp_path):
    text = _conn("CRM", "duckdb:///a.duckdb")
    ws = _write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(ws, environ={})
    assert str(excinfo.value).startswith("connections[0].name: ")


def test_unsupported_url_scheme_rejected(tmp_path):
    text = _conn("crm", "mysql://h/db")
    ws = _write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(ws, environ={})
    assert str(excinfo.value).startswith("connections[0].url: ")


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)