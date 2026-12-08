# hotdocs-criterion: sha256:bc1568e6d9b2cc168853ee7a8618ed18309c59d540e7345e9908556b5f659cc8
"""AC-CFG-004: load_config rejects unknown keys/tables, wrong types and out-of-set values
with a ConfigError whose message starts with the offending dotted key (R-CFG-002)."""

import pytest

import fp_config


def write_toml(workspace, text):
    path = workspace / "factpull.toml"
    path.write_text(text, encoding="utf-8")
    return path


def load_error_message(workspace):
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})
    err = excinfo.value
    assert isinstance(err, ValueError)
    return str(err)


def test_unknown_key_in_sources_table(tmp_path):
    write_toml(tmp_path, "[sources]\npath = [\"x\"]")
    message = load_error_message(tmp_path)
    assert message == "sources.path: unknown key"


def test_unknown_top_level_table_outputs(tmp_path):
    write_toml(tmp_path, "[outputs]\ntarget = \"duckdb\"")
    message = load_error_message(tmp_path)
    assert message.startswith("outputs: ")


def test_wrong_type_for_extract_chunk_chars(tmp_path):
    write_toml(tmp_path, "[extract]\nchunk_chars = \"6000\"")
    message = load_error_message(tmp_path)
    assert message.startswith("extract.chunk_chars: ")


def test_model_provider_outside_its_set(tmp_path):
    write_toml(tmp_path, "[model]\nprovider = \"openai\"")
    message = load_error_message(tmp_path)
    assert message.startswith("model.provider: ")