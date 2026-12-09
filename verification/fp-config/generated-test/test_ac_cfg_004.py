# hotdocs-criterion: sha256:65a1d65e7b8b5679da57b39ebb8f5cd461a817ce53a0a90746364197dd0bc0f0
"""AC-CFG-004: load_config rejects unknown keys/tables, wrong types and
out-of-set values with a ConfigError naming the offending dotted key."""

import pytest

import fp_config


def write_toml(workspace, text):
    path = workspace / "factpull.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_unknown_key_in_known_table(tmp_path):
    write_toml(tmp_path, '[sources]\npath = ["x"]\n')
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value) == "sources.path: unknown key"


def test_unknown_top_level_table(tmp_path):
    write_toml(tmp_path, '[outputs]\ntarget = "duckdb"\n')
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("outputs: ")


def test_wrong_type_chunk_chars(tmp_path):
    write_toml(tmp_path, '[extract]\nchunk_chars = "6000"\n')
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("extract.chunk_chars: ")


def test_provider_outside_set(tmp_path):
    write_toml(tmp_path, '[model]\nprovider = "openai"\n')
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(tmp_path), environ={})
    assert str(excinfo.value).startswith("model.provider: ")


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)