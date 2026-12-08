# hotdocs-criterion: sha256:4a62b9e6471eee3ead055e2a30d4e4db0fdc07b99e1a0511d0e741d4b86486a8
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


def test_unterminated_table_header_raises_invalid_toml(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("[sources\n", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith("factpull.toml: "), message
    assert "invalid TOML" in message, message


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)