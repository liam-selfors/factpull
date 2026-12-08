# hotdocs-criterion: sha256:68bbee529db87d5b8c5142b460cc617113d15157b7685208b042bfb5831b873c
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

    cfg_a = fp_config.load_config(str(a), environ={})
    cfg_b = fp_config.load_config(str(b), environ={})

    assert list(field(cfg_a, "connections")) == list(field(cfg_b, "connections"))
    assert field(cfg_a, "model") == field(cfg_b, "model")
    assert field(cfg_a, "extract") == field(cfg_b, "extract")
    assert list(field(field(cfg_a, "sources"), "exclude")) == list(
        field(field(cfg_b, "sources"), "exclude")
    )
    assert field(field(cfg_a, "output"), "target") == field(
        field(cfg_b, "output"), "target"
    )
    assert field(field(cfg_a, "output"), "postgres_url") == field(
        field(cfg_b, "output"), "postgres_url"
    )

    lines = text.splitlines()
    assert "[extract]" in lines
    idx = lines.index("[extract]")
    assert idx > 0
    assert lines[idx - 1].startswith("#")