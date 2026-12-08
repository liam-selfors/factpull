# hotdocs-criterion: sha256:49752baf019646d72f6c6fb1f34d02413b09dc7c6663ccea7997714309e1a312
import pytest

import fp_config


CASES = [
    ("[extract]\nchunk_chars = 1000\noverlap_chars = 1000\n", "extract.overlap_chars: "),
    ("[extract]\nchunk_chars = 499\n", "extract.chunk_chars: "),
    ("[extract]\nmin_confidence = 1.5\n", "extract.min_confidence: "),
    ("[output]\ntarget = \"postgres\"\n", "output.postgres_url: "),
]


@pytest.mark.parametrize("toml_text,prefix", CASES)
def test_invalid_values_raise_config_error_with_dotted_key(tmp_path, toml_text, prefix):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    message = str(excinfo.value)
    assert message.startswith(prefix), (prefix, message)


def test_config_error_is_value_error():
    assert issubclass(fp_config.ConfigError, ValueError)