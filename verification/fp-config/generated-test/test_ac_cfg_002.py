# hotdocs-criterion: sha256:44ac1a7332bae36fcf1309de6f07c04bb12f20cd7485e07af2f88c3a1b426dd0
import pytest

import fp_config


def test_missing_file_raises_not_found(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    assert not (workspace / "factpull.toml").exists()

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "not found" in message, message


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)


def test_unterminated_table_raises_invalid_toml(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("[sources", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "invalid TOML" in message, message


def test_unterminated_table_with_newline_raises_invalid_toml(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("[sources\n", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "invalid TOML" in message, message