# hotdocs-criterion: sha256:7ae53fa98d815faa1c8f624878c74b42604a647b683fa33189a1c8d7ef4cc42a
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


def test_missing_file_error_is_value_error(tmp_path):
    with pytest.raises(ValueError):
        fp_config.load_config(str(tmp_path), environ={})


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