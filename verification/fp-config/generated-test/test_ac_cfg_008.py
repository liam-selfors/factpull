# hotdocs-criterion: sha256:1f7f4bf6ed5381f7da1a80e7dd558fa0c087e6685abe3eceae8d6858288eb346
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rel(path, workspace):
    return os.path.relpath(os.path.realpath(path), os.path.realpath(workspace))


def test_default_config_text_equals_empty_file_config(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()

    text = fp_config.default_config_text()
    assert isinstance(text, str)
    (a / "factpull.toml").write_text(text, encoding="utf-8")
    (b / "factpull.toml").write_text("", encoding="utf-8")

    cfg_a = fp_config.load_config(str(a), environ={})
    cfg_b = fp_config.load_config(str(b), environ={})

    ws_a = field(cfg_a, "workspace")
    ws_b = field(cfg_b, "workspace")
    assert os.path.realpath(ws_a) == os.path.realpath(str(a))
    assert os.path.realpath(ws_b) == os.path.realpath(str(b))

    # Parts not derived from the workspace are equal outright.
    assert field(cfg_a, "connections") == field(cfg_b, "connections")
    assert list(field(cfg_a, "connections")) == []
    assert field(cfg_a, "model") == field(cfg_b, "model")
    assert field(cfg_a, "extract") == field(cfg_b, "extract")

    src_a = field(cfg_a, "sources")
    src_b = field(cfg_b, "sources")
    assert list(field(src_a, "exclude")) == list(field(src_b, "exclude"))

    paths_a = list(field(src_a, "paths"))
    paths_b = list(field(src_b, "paths"))
    assert len(paths_a) == len(paths_b)
    for pa, pb in zip(paths_a, paths_b):
        assert os.path.isabs(pa)
        assert os.path.isabs(pb)
        assert _rel(pa, ws_a) == _rel(pb, ws_b)

    out_a = field(cfg_a, "output")
    out_b = field(cfg_b, "output")
    assert field(out_a, "target") == field(out_b, "target")
    assert field(out_a, "postgres_url") == field(out_b, "postgres_url")
    for name in ("project_dir", "duckdb_path"):
        va = field(out_a, name)
        vb = field(out_b, name)
        assert os.path.isabs(va)
        assert os.path.isabs(vb)
        assert _rel(va, ws_a) == _rel(vb, ws_b)

    # A comment line appears before the [extract] table.
    lines = text.splitlines()
    extract_idx = next(
        i for i, line in enumerate(lines) if line.strip() == "[extract]"
    )
    assert any(line.startswith("#") for line in lines[:extract_idx])