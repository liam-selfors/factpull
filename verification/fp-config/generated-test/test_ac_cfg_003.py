# hotdocs-criterion: sha256:5e6fc519294bab9eb7ca05b648993f9d8cfdc3246f43fb87f253191e27f65d04
"""AC-CFG-003: load_config rejects out-of-range or missing required values
with a ConfigError whose message starts with the offending dotted key."""

import pytest

import fp_config


CASES = [
    ("[extract]\nchunk_chars = 1000\noverlap_chars = 1000", "extract.overlap_chars: "),
    ("[extract]\nchunk_chars = 499", "extract.chunk_chars: "),
    ("[extract]\nmin_confidence = 1.5", "extract.min_confidence: "),
    ("[output]\ntarget = \"postgres\"", "output.postgres_url: "),
]


@pytest.mark.parametrize("toml_text,prefix", CASES)
def test_ac_cfg_003_invalid_values_raise_config_error(tmp_path, toml_text, prefix):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(toml_text + "\n", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert message.startswith(prefix), (
        "expected message starting " + repr(prefix) + ", got " + repr(message)
    )