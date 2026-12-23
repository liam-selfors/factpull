# hotdocs-criterion: sha256:7170c51d16daa1ef4a4176c078d6ce6cce0800a4b41fd0e53d98a89d1ff0a638
import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_trans_005_invalid_utf8_byte_becomes_lone_surrogate(tmp_path):
    path = tmp_path / "t.vtt"
    path.write_bytes(
        b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Ship \xff it.\n"
    )

    conversation = transcript_reader.read_transcript(str(path), "sources/t.vtt")

    messages = field(conversation, "messages")
    assert len(messages) == 1
    assert field(messages[0], "text") == "Ship \udcff it."