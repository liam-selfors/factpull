# hotdocs-criterion: sha256:dfbf02420262261192928962c97547d436b77ca41ae14ae097408899ae8e567f
"""AC-CFG-004: load_config rejects unknown keys/tables, wrong types and out-of-set values."""

import pytest

import fp_config


def _write_toml(workspace, text):
    path = workspace / "factpull.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _load_error(workspace, text):
    _write_toml(workspace, text)
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})
    return excinfo.value


def _message(exc):
    if exc.args:
        return str(exc.args[0])
    return str(exc)


def test_unknown_key_in_known_table_has_exact_message(tmp_path):
    exc = _load_error(tmp_path, "[sources]\npath = [\"x\"]")
    assert isinstance(exc, ValueError)
    assert _message(exc) == "sources.path: unknown key"
    assert str(exc) == "sources.path: unknown key"


def test_unknown_table_message_starts_with_table_name(tmp_path):
    exc = _load_error(tmp_path, "[outputs]\ntarget = \"duckdb\"")
    assert isinstance(exc, ValueError)
    assert str(exc).startswith("outputs: ")


def test_wrong_type_message_starts_with_dotted_key(tmp_path):
    exc = _load_error(tmp_path, "[extract]\nchunk_chars = \"6000\"")
    assert isinstance(exc, ValueError)
    assert str(exc).startswith("extract.chunk_chars: ")


def test_value_outside_set_message_starts_with_dotted_key(tmp_path):
    exc = _load_error(tmp_path, "[model]\nprovider = \"openai\"")
    assert isinstance(exc, ValueError)
    assert str(exc).startswith("model.provider: ")