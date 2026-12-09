# hotdocs-criterion: sha256:480c51898eff242cceecc8e9e9fe6035d25bf196271f5d2ba06845b5b7d03ac1
import os

import fp_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_exact(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def test_ac_cfg_008_default_text_loads_to_defaults_and_extract_header_commented(tmp_path):
    text = fp_config.default_config_text()
    assert isinstance(text, str)

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    _write_exact(os.path.join(str(a), "factpull.toml"), text)
    _write_exact(os.path.join(str(b), "factpull.toml"), "")

    cfg_a = fp_config.load_config(str(a), {})
    cfg_b = fp_config.load_config(str(b), {})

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