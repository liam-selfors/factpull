# hotdocs-criterion: sha256:34e2ce7569f61fb42999295cf69203ecf22b175a56963fc8adab3cec892b8a82
"""AC-CFG-004: load_config raises ConfigError naming the offending dotted key.

Covers R-CFG-002.
"""

import pytest

import fp_config


def _write_toml(workspace, text):
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")


def _load_error(workspace):
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})
    return excinfo.value


def _message(error):
    return str(error)


def test_configerror_is_valueerror():
    assert issubclass(fp_config.ConfigError, ValueError)


def test_unknown_key_in_known_table(tmp_path):
    _write_toml(tmp_path, '[sources]\npath = ["x"]')
    error = _load_error(tmp_path)
    assert _message(error) == "sources.path: unknown key"


def test_unknown_top_level_table(tmp_path):
    _write_toml(tmp_path, '[outputs]\ntarget = "duckdb"')
    error = _load_error(tmp_path)
    assert _message(error).startswith("outputs: ")


def test_wrong_type_for_chunk_chars(tmp_path):
    _write_toml(tmp_path, '[extract]\nchunk_chars = "6000"')
    error = _load_error(tmp_path)
    assert _message(error).startswith("extract.chunk_chars: ")


def test_model_provider_outside_its_set(tmp_path):
    _write_toml(tmp_path, '[model]\nprovider = "openai"')
    error = _load_error(tmp_path)
    assert _message(error).startswith("model.provider: ")