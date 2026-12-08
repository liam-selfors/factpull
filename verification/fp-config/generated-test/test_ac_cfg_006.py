# hotdocs-criterion: sha256:66ae3e4e661eec24202d2d79c46617f8dfdf25663e770128856066d65d61d7f8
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


def test_duplicate_connection_name_raises_on_second_index(tmp_path):
    text = (
        connection_block("crm", "duckdb:///a.duckdb")
        + connection_block("crm", "sqlite:///b.db")
    )
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert message.startswith("connections[1].name: "), message


def test_uppercase_connection_name_raises(tmp_path):
    text = connection_block("CRM", "duckdb:///a.duckdb")
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    message = str(excinfo.value)
    assert message.startswith("connections[0].name: "), message


def test_unsupported_url_scheme_raises(tmp_path):
    text = connection_block("crm", "mysql://h/db")
    write_toml(tmp_path, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    message = str(excinfo.value)
    assert message.startswith("connections[0].url: "), message