# hotdocs-criterion: sha256:68e2d879f1b30a33ec3426d5333e106ccbdc82d17be0b56841d35d8654ba3fcc
"""AC-CFG-003: load_config rejects out-of-range extract values and a
postgres target without a postgres_url, naming the offending dotted key."""

import pytest

import fp_config


CASES = [
    (
        "[extract]\nchunk_chars = 1000\noverlap_chars = 1000",
        "extract.overlap_chars: ",
    ),
    (
        "[extract]\nchunk_chars = 499",
        "extract.chunk_chars: ",
    ),
    (
        "[extract]\nmin_confidence = 1.5",
        "extract.min_confidence: ",
    ),
    (
        '[output]\ntarget = "postgres"',
        "output.postgres_url: ",
    ),
]


def message_of(exc):
    if exc.args and isinstance(exc.args[0], str):
        return exc.args[0]
    return str(exc)


@pytest.mark.parametrize(
    "toml_text,prefix",
    CASES,
    ids=["overlap_not_below_chunk", "chunk_below_500", "confidence_above_1", "postgres_without_url"],
)
def test_ac_cfg_003_invalid_value_raises_config_error(tmp_path, toml_text, prefix):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(toml_text + "\n", encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    assert isinstance(excinfo.value, ValueError)
    message = message_of(excinfo.value)
    assert message.startswith(prefix), (
        "expected message starting " + repr(prefix) + ", got " + repr(message)
    )