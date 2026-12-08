# hotdocs-criterion: sha256:aad84f7a61cb5d7d0f1855506444f9c586472c17a1ff73a27c6f2fa5080a55ad
import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cfg_008_default_text_loads_to_defaults_and_extract_header_commented(tmp_path):
    text = fp_config.default_config_text()
    assert isinstance(text, str)

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "factpull.toml").write_text(text, encoding="utf-8")
    (b / "factpull.toml").write_text("", encoding="utf-8")

    cfg_a = fp_config.load_config(str(a), {})
    cfg_b = fp_config.load_config(str(b), {})

    assert field(cfg_a, "connections") == field(cfg_b, "connections")
    assert field(cfg_a, "model") == field(cfg_b, "model")
    assert field(cfg_a, "extract") == field(cfg_b, "extract")
    assert field(field(cfg_a, "sources"), "exclude") == field(field(cfg_b, "sources"), "exclude")
    assert field(field(cfg_a, "output"), "target") == field(field(cfg_b, "output"), "target")
    assert field(field(cfg_a, "output"), "postgres_url") == field(field(cfg_b, "output"), "postgres_url")

    lines = text.splitlines()
    idx = [i for i, line in enumerate(lines) if line == "[extract]"]
    assert len(idx) == 1, "expected exactly one '[extract]' header line"
    i = idx[0]
    assert i > 0, "'[extract]' must not be the first line"
    assert lines[i - 1].startswith("#")