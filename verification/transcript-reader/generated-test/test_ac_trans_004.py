# hotdocs-criterion: sha256:7e9905d72b0c20fc22eb30a6237e90b9731db69f350c2d84de09d0e936e371c6
import os

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_trans_004_conv_records_loaded_from_tool_root(tmp_path):
    # An empty repo root with no gen subdirectory.
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []

    # The transcript file lives outside r so r stays empty.
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    path = src_dir / "c.srt"
    path.write_bytes("1\n00:00:01,000 --> 00:00:02,000\nCy: Hello\n".encode("utf-8"))

    conv = transcript_reader.read_transcript(str(path), "sources/c.srt", repo_root=str(r))

    messages = field(conv, "messages")
    assert len(messages) == 1
    message = messages[0]
    assert field(message, "sender") == "speaker:Cy"
    assert field(message, "text") == "Hello"