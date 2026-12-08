# hotdocs-criterion: sha256:57dc8cbbcef215566f53f7de7a079e53df4831efbc0da18b5bf642b5a39a4a7e
import pytest

import fp_config


def connection_block(name, url):
    return (
        "[[connections]]\n"
        + "name = " + repr(name) + "\n"
        + "url = " + repr(url) + "\n"
        + "\n"
    )


def write_config(workspace, text):
    path = workspace / "factpull.toml"
    path.write_text(text, encoding="utf-8")
    return path


CASES = [
    (
        "duplicate_name",
        [("crm", "duckdb:///a.duckdb"), ("crm", "sqlite:///b.db")],
        "connections[1].name: ",
    ),
    (
        "uppercase_name",
        [("CRM", "duckdb:///a.duckdb")],
        "connections[0].name: ",
    ),
    (
        "unsupported_scheme",
        [("crm", "mysql://h/db")],
        "connections[0].url: ",
    ),
]


@pytest.mark.parametrize(
    "connections,expected_prefix",
    [(c[1], c[2]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_connection_validation_errors(tmp_path, connections, expected_prefix):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    text = ""
    for name, url in connections:
        text = text + connection_block(name, url)
    write_config(workspace, text)

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith(expected_prefix), (
        "expected message starting " + repr(expected_prefix) + ", got " + repr(message)
    )


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)