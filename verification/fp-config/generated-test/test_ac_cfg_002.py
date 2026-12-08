# hotdocs-criterion: sha256:d4cdd9e04395050cb1496e832e6aeb628c56b280f62db8b3c36fd39c2bacd136
import fp_config
import pytest


def test_missing_file_raises_not_found(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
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