# hotdocs-criterion: sha256:d58bdcb006ca999f6e2e20120d1ecdec855b1d33610995e5bb285ca298c548b3
import os

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_trans_004_conv_records_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(r) == []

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

    # repo_root stays without a gen directory: the dependency came from the tool root.
    assert not (r / "gen").exists()