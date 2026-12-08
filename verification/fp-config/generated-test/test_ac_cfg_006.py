# hotdocs-criterion: sha256:aac34769f6e6b54a4b37572618093ffd7d273ea2e0e477d9e2284cf46d0fb179
import pytest

import fp_config


def write_toml(workspace, connections):
    text = ""
    for name, url in connections:
        text += "[[connections]]\n"
        text += "name = " + '"' + name + '"' + "\n"
        text += "url = " + '"' + url + '"' + "\n"
        text += "\n"
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")


def test_duplicate_connection_name_reports_second_index(tmp_path):
    write_toml(
        tmp_path,
        [("crm", "duckdb:///a.duckdb"), ("crm", "sqlite:///b.db")],
    )
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[1].name: ")


def test_uppercase_connection_name_rejected(tmp_path):
    write_toml(tmp_path, [("CRM", "duckdb:///a.duckdb")])
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[0].name: ")


def test_unsupported_url_scheme_rejected(tmp_path):
    write_toml(tmp_path, [("crm", "mysql://h/db")])
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[0].url: ")


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)