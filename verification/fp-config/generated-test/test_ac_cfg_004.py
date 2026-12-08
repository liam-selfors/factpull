# hotdocs-criterion: sha256:c7545adb1eda974807ccf22fcc46ef0b0273cf4a86ea55275cb9f00280db4f61
import pytest

import fp_config


CASES = [
    ('[sources]\npath = ["x"]\n', "exact", "sources.path: unknown key"),
    ('[outputs]\ntarget = "duckdb"\n', "prefix", "outputs: "),
    ('[extract]\nchunk_chars = "6000"\n', "prefix", "extract.chunk_chars: "),
    ('[model]\nprovider = "openai"\n', "prefix", "model.provider: "),
]


@pytest.mark.parametrize("toml_text,mode,expected", CASES)
def test_load_config_rejects_bad_config(tmp_path, toml_text, mode, expected):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    with pytest.raises(fp_config.ConfigError) as excinfo:
        fp_config.load_config(str(workspace), environ={})

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    if mode == "exact":
        assert message == expected, message
    else:
        assert message.startswith(expected), message