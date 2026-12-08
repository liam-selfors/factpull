# hotdocs-criterion: sha256:1fe6f7a1336df9decba543bd059131293e508f7757171490c7fa459568adac4c
"""AC-CFG-008: default_config_text() loads to exactly the defaults, and the
"[extract]" header is immediately preceded by a comment line."""

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_008_default_config_text_loads_to_defaults(tmp_path):
    text = fp_config.default_config_text()
    assert isinstance(text, str)

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "factpull.toml").write_text(text, encoding="utf-8")
    (b / "factpull.toml").write_text("", encoding="utf-8")

    cfg_a = fp_config.load_config(str(a), environ={})
    cfg_b = fp_config.load_config(str(b), environ={})

    assert field(cfg_a, "connections") == field(cfg_b, "connections")
    assert field(cfg_a, "model") == field(cfg_b, "model")
    assert field(cfg_a, "extract") == field(cfg_b, "extract")

    sources_a = field(cfg_a, "sources")
    sources_b = field(cfg_b, "sources")
    assert field(sources_a, "exclude") == field(sources_b, "exclude")

    output_a = field(cfg_a, "output")
    output_b = field(cfg_b, "output")
    assert field(output_a, "target") == field(output_b, "target")
    assert field(output_a, "postgres_url") == field(output_b, "postgres_url")

    lines = text.splitlines()
    assert "[extract]" in lines, "no line exactly '[extract]' in default_config_text()"
    idx = lines.index("[extract]")
    assert idx > 0, "'[extract]' is the first line; no preceding comment line"
    assert lines[idx - 1].startswith("#"), (
        "line before '[extract]' does not start with '#': " + repr(lines[idx - 1])
    )