# hotdocs-criterion: sha256:576714179a8f7d9fd31d7e4b6cd9e9f1712a57f5dd8fcab51b0110e890098706
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_empty_factpull_toml_gives_defaults_resolved_against_workspace(tmp_path):
    w = str(tmp_path)
    (tmp_path / "factpull.toml").write_text("", encoding="utf-8")

    config = fp_config.load_config(w)

    ws = os.path.abspath(w)
    assert field(config, "workspace") == ws
    assert os.path.isabs(field(config, "workspace"))

    sources = field(config, "sources")
    assert list(field(sources, "paths")) == [os.path.join(ws, "sources")]

    output = field(config, "output")
    assert field(output, "project_dir") == os.path.join(ws, "model")
    assert field(output, "duckdb_path") == os.path.join(ws, "factpull.duckdb")

    extract = field(config, "extract")
    assert field(extract, "chunk_chars") == 6000
    assert field(extract, "overlap_chars") == 400
    assert field(extract, "passes") == 2

    model = field(config, "model")
    assert field(model, "extract_model") == "claude-sonnet-5-5"

    assert list(field(config, "connections")) == []


def test_relative_source_path_resolved_and_absolute_kept(tmp_path):
    w = str(tmp_path)
    text = "[sources]\npaths = [" + '"in"' + ", " + '"/abs/docs"' + "]\n"
    (tmp_path / "factpull.toml").write_text(text, encoding="utf-8")

    config = fp_config.load_config(w)

    ws = os.path.abspath(w)
    sources = field(config, "sources")
    assert list(field(sources, "paths")) == [os.path.join(ws, "in"), "/abs/docs"]