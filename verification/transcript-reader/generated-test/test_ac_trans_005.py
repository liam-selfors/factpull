# hotdocs-criterion: sha256:0bead946f81264026ee09ce3da0c346a7a5489e80ca87f28279f5e6c3ee6aa0e
"""AC-TRANS-005: read_transcript decodes cp1252, UTF-16 LE with a mark,
and damaged UTF-8 through text-decoder before reading cues."""

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    repo_root = tmp_path / "repo"
    repo_root.mkdir(exist_ok=True)
    return transcript_reader.read_transcript(
        str(path), "sources/" + name, repo_root=str(repo_root)
    )


def test_cp1252_vtt(tmp_path):
    data = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Jos\xe9>Ship it.\n"
    conv = _read(tmp_path, "t.vtt", data)
    messages = list(field(conv, "messages"))
    assert len(messages) == 1
    assert field(messages[0], "sender") == "speaker:Jos\u00e9"
    assert field(messages[0], "text") == "Ship it."


def test_utf16_le_with_mark_vtt(tmp_path):
    text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Jos\u00e9>Ship it.\n"
    data = b"\xff\xfe" + text.encode("utf-16-le")
    conv = _read(tmp_path, "u.vtt", data)
    messages = list(field(conv, "messages"))
    assert len(messages) == 1
    assert field(messages[0], "sender") == "speaker:Jos\u00e9"


def test_damaged_utf8_vtt_keeps_lone_surrogate(tmp_path):
    data = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ren\xc3\xa9e>Ship \xff it.\n"
    conv = _read(tmp_path, "d.vtt", data)
    messages = list(field(conv, "messages"))
    assert len(messages) == 1
    assert field(messages[0], "text") == "Ship \udcff it."