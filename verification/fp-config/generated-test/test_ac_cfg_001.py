# hotdocs-criterion: sha256:70ab3af731558afbfd9bed5f5a5590a909ea8efee7a780d1079e661b7c5fbef2
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_toml(directory, text):
    path = os.path.join(str(directory), "factpull.toml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def _assert_defaults(cfg, abs_w):
    sources = field(cfg, "sources")
    output = field(cfg, "output")
    extract = field(cfg, "extract")
    model = field(cfg, "model")

    assert list(field(sources, "paths")) == [os.path.join(abs_w, "sources")]
    assert field(output, "project_dir") == os.path.join(abs_w, "model")
    assert field(output, "duckdb_path") == os.path.join(abs_w, "factpull.duckdb")
    assert field(extract, "chunk_chars") == 6000
    assert field(extract, "overlap_chars") == 400
    assert field(model, "extract_model") == "claude-sonnet-5-5"
    assert list(field(cfg, "connections")) == []
    assert field(cfg, "workspace") == abs_w
    assert os.path.isabs(field(cfg, "workspace"))


def test_empty_file_yields_defaults_resolved_against_workspace(tmp_path):
    w = str(tmp_path)
    _write_toml(w, "")
    abs_w = os.path.abspath(w)

    cfg = fp_config.load_config(w, environ={})

    _assert_defaults(cfg, abs_w)


def test_empty_file_with_relative_workspace_argument(tmp_path, monkeypatch):
    ws = tmp_path / "w"
    ws.mkdir()
    _write_toml(ws, "")
    monkeypatch.chdir(str(tmp_path))
    abs_w = os.path.abspath("w")

    cfg = fp_config.load_config("w", environ={})

    _assert_defaults(cfg, abs_w)


def test_sources_paths_relative_resolved_and_absolute_unchanged(tmp_path):
    w = str(tmp_path)
    _write_toml(w, "[sources]\npaths = [\"in\", \"/abs/docs\"]")
    abs_w = os.path.abspath(w)

    cfg = fp_config.load_config(w, environ={})

    sources = field(cfg, "sources")
    assert list(field(sources, "paths")) == [os.path.join(abs_w, "in"), "/abs/docs"]