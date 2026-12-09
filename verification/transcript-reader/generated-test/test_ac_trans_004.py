# hotdocs-criterion: sha256:9d516bbade12b3ea96c4aaeac873768a1d8b68e555d2d3bc4c14221ca590982a
import os

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_conv_records_loaded_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    sources = tmp_path / "files"
    sources.mkdir()
    path = sources / "c.srt"
    path.write_bytes("1\n00:00:01,000 --> 00:00:02,000\nCy: Hello\n".encode("utf-8"))

    conv = transcript_reader.read_transcript(str(path), "sources/c.srt", repo_root=str(r))

    messages = list(field(conv, "messages"))
    assert len(messages) == 1
    message = messages[0]
    assert field(message, "sender") == "speaker:Cy"
    assert field(message, "text") == "Hello"

    # The temporary repo root must not have gained a gen directory.
    assert not os.path.exists(os.path.join(str(r), "gen"))