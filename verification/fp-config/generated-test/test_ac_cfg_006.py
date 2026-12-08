# hotdocs-criterion: sha256:983598d7af431d710b989a3dfe727f4a7c4816ebd56d271722560ad6d76b4968
import pytest

import fp_config


def write_toml(workspace, text):
    path = workspace / "factpull.toml"
    path.write_text(text, encoding="utf-8")
    return path


def connection_block(name, url):
    return (
        "[[connections]]\n"
        + "name = " + toml_str(name) + "\n"
        + "url = " + toml_str(url) + "\n"
        + "\n"
    )


def toml_str(value):
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped + '"'


def test_duplicate_connection_name_rejected_at_second_index(tmp_path):
    text = connection_block("crm", "duckdb:///a.duckdb") + connection_block(
        "crm", "sqlite:///b.db"
    )
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[1].name: ")


def test_uppercase_connection_name_rejected(tmp_path):
    text = connection_block("CRM", "duckdb:///a.duckdb")
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[0].name: ")


def test_unsupported_url_scheme_rejected(tmp_path):
    text = connection_block("crm", "mysql://h/db")
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("connections[0].url: ")


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)