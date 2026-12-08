# hotdocs-criterion: sha256:2e4cac8f16d42355c35d9b2f3b308adbbb5435b5eb388f27b528b5afb198c09d
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_toml(workspace, text):
    with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_empty_file_yields_defaults_resolved_against_workspace(tmp_path):
    w = str(tmp_path)
    _write_toml(w, "")
    abs_w = os.path.abspath(w)

    config = fp_config.load_config(w, environ={})

    sources = field(config, "sources")
    output = field(config, "output")
    extract = field(config, "extract")
    model = field(config, "model")

    assert list(field(sources, "paths")) == [os.path.join(abs_w, "sources")]
    assert field(output, "project_dir") == os.path.join(abs_w, "model")
    assert field(output, "duckdb_path") == os.path.join(abs_w, "factpull.duckdb")
    assert field(extract, "chunk_chars") == 6000
    assert field(extract, "overlap_chars") == 400
    assert field(model, "extract_model") == "claude-sonnet-5-5"
    assert list(field(config, "connections")) == []
    assert field(config, "workspace") == abs_w
    assert os.path.isabs(field(config, "workspace"))


def test_relative_source_path_resolved_and_absolute_kept(tmp_path):
    w = str(tmp_path)
    _write_toml(w, "[sources]\npaths = [\"in\", \"/abs/docs\"]")
    abs_w = os.path.abspath(w)

    config = fp_config.load_config(w, environ={})

    sources = field(config, "sources")
    assert list(field(sources, "paths")) == [os.path.join(abs_w, "in"), "/abs/docs"]