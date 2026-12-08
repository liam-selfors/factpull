# hotdocs-criterion: sha256:cb056f5dabc909837ef27f1e8b3e909669724d404800e7d42b71a838921a3f7c
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def same_path(actual, expected):
    actual = os.fspath(actual)
    assert os.path.isabs(actual), actual
    assert os.path.realpath(actual) == os.path.realpath(expected), (actual, expected)


def test_empty_file_gives_defaults(tmp_path):
    w = str(tmp_path)
    (tmp_path / "factpull.toml").write_text("", encoding="utf-8")

    cfg = fp_config.load_config(w, environ={})

    sources = field(cfg, "sources")
    paths = list(field(sources, "paths"))
    assert len(paths) == 1
    same_path(paths[0], os.path.join(w, "sources"))

    output = field(cfg, "output")
    same_path(field(output, "project_dir"), os.path.join(w, "model"))
    same_path(field(output, "duckdb_path"), os.path.join(w, "factpull.duckdb"))

    extract = field(cfg, "extract")
    assert field(extract, "chunk_chars") == 6000
    assert field(extract, "overlap_chars") == 400

    model = field(cfg, "model")
    assert field(model, "extract_model") == "claude-sonnet-5-5"

    assert list(field(cfg, "connections")) == []

    same_path(field(cfg, "workspace"), os.path.abspath(w))


def test_sources_paths_relative_and_absolute(tmp_path):
    w = str(tmp_path)
    (tmp_path / "factpull.toml").write_text(
        "[sources]\npaths = [\"in\", \"/abs/docs\"]\n", encoding="utf-8"
    )

    cfg = fp_config.load_config(w, environ={})

    paths = [os.fspath(p) for p in field(field(cfg, "sources"), "paths")]
    assert len(paths) == 2
    same_path(paths[0], os.path.join(w, "in"))
    assert paths[1] == "/abs/docs"