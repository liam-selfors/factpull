# hotdocs-criterion: sha256:96077e9d8c7a37b78080325515632af9b3a7a670b62d7b9085aed5f8cb1c3fff
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_empty_file_yields_defaults_resolved_against_workspace(tmp_path):
    w = str(tmp_path)
    _write(os.path.join(w, "factpull.toml"), "")

    cfg = fp_config.load_config(w)

    abs_w = os.path.abspath(w)
    assert field(cfg, "workspace") == abs_w
    assert os.path.isabs(field(cfg, "workspace"))

    sources = field(cfg, "sources")
    assert list(field(sources, "paths")) == [os.path.join(abs_w, "sources")]

    output = field(cfg, "output")
    assert field(output, "project_dir") == os.path.join(abs_w, "model")
    assert field(output, "duckdb_path") == os.path.join(abs_w, "factpull.duckdb")

    extract = field(cfg, "extract")
    assert field(extract, "chunk_chars") == 6000
    assert field(extract, "overlap_chars") == 400

    model = field(cfg, "model")
    assert field(model, "extract_model") == "claude-sonnet-5-5"

    assert list(field(cfg, "connections")) == []


def test_relative_workspace_argument_becomes_absolute(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    w.mkdir()
    _write(str(w / "factpull.toml"), "")
    monkeypatch.chdir(str(tmp_path))

    cfg = fp_config.load_config("ws")

    abs_w = os.path.abspath(str(w))
    assert field(cfg, "workspace") == abs_w
    sources = field(cfg, "sources")
    assert list(field(sources, "paths")) == [os.path.join(abs_w, "sources")]
    output = field(cfg, "output")
    assert field(output, "project_dir") == os.path.join(abs_w, "model")
    assert field(output, "duckdb_path") == os.path.join(abs_w, "factpull.duckdb")


def test_sources_paths_relative_resolved_absolute_unchanged(tmp_path):
    w = str(tmp_path)
    _write(
        os.path.join(w, "factpull.toml"),
        "[sources]\npaths = [\"in\", \"/abs/docs\"]",
    )

    cfg = fp_config.load_config(w)

    abs_w = os.path.abspath(w)
    sources = field(cfg, "sources")
    assert list(field(sources, "paths")) == [os.path.join(abs_w, "in"), "/abs/docs"]