# hotdocs-criterion: sha256:2b152fb81cb3ddd4908d93c32a46c8a822268e668700b79673d4ab30f98ea31b
import pytest

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_workspace(tmp_path, name, text):
    ws = tmp_path / name
    ws.mkdir()
    (ws / "factpull.toml").write_text(text, encoding="utf-8")
    return str(ws)


def assert_config_error(workspace, prefix):
    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(workspace, environ={})
    message = str(excinfo.value)
    assert message.startswith(prefix), message


def test_overlap_not_below_chunk_chars(tmp_path):
    ws = write_workspace(
        tmp_path, "w1", "[extract]\nchunk_chars = 1000\noverlap_chars = 1000\n"
    )
    assert_config_error(ws, "extract.overlap_chars: ")


def test_chunk_chars_below_minimum(tmp_path):
    ws = write_workspace(tmp_path, "w2", "[extract]\nchunk_chars = 499\n")
    assert_config_error(ws, "extract.chunk_chars: ")


def test_min_confidence_out_of_range(tmp_path):
    ws = write_workspace(tmp_path, "w3", "[extract]\nmin_confidence = 1.5\n")
    assert_config_error(ws, "extract.min_confidence: ")


def test_passes_zero_rejected(tmp_path):
    ws = write_workspace(tmp_path, "w4", "[extract]\npasses = 0\n")
    assert_config_error(ws, "extract.passes: ")


def test_passes_six_rejected(tmp_path):
    ws = write_workspace(tmp_path, "w5", "[extract]\npasses = 6\n")
    assert_config_error(ws, "extract.passes: ")


def test_passes_three_accepted(tmp_path):
    ws = write_workspace(tmp_path, "w6", "[extract]\npasses = 3\n")
    config = fp_config.load_config(ws, environ={})
    extract = field(config, "extract")
    assert field(extract, "passes") == 3


def test_postgres_target_requires_url(tmp_path):
    ws = write_workspace(tmp_path, "w7", '[output]\ntarget = "postgres"\n')
    assert_config_error(ws, "output.postgres_url: ")