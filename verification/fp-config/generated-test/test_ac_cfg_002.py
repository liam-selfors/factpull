# hotdocs-criterion: sha256:14a3ba499e6e2cee002cfd2f99f4b66ff0326cff4ac24872fcef46764bac18c3
import pytest

import fp_config


def test_missing_factpull_toml_raises_not_found(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    assert not (workspace / "factpull.toml").exists()

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "not found" in message, message


def test_missing_factpull_toml_error_is_value_error(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()

    with pytest.raises(ValueError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    assert isinstance(excinfo.value, fp_config.ConfigError)


def test_unterminated_table_header_raises_invalid_toml(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("[sources", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "invalid TOML" in message, message


def test_unterminated_table_header_with_default_environ(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("[sources", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace))

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "invalid TOML" in message, message