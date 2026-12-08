# hotdocs-criterion: sha256:64e72016d3b76e63c2e75641d3d40c25ad561f9c6eb3d214772066d2cb18a993
import pytest

import fp_config


CASES = [
    ("[extract]\nchunk_chars = 1000\noverlap_chars = 1000", "extract.overlap_chars: "),
    ("[extract]\nchunk_chars = 499", "extract.chunk_chars: "),
    ("[extract]\nmin_confidence = 1.5", "extract.min_confidence: "),
    ("[output]\ntarget = \"postgres\"", "output.postgres_url: "),
]


@pytest.mark.parametrize("toml_text, prefix", CASES)
def test_invalid_values_raise_config_error_with_dotted_key(tmp_path, toml_text, prefix):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith(prefix), (
        "expected message starting " + repr(prefix) + ", got " + repr(message)
    )


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)