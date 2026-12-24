# hotdocs-criterion: sha256:ac21f5ebbc2ba819612af093185b4174e67eafb2c2f8111cc5919df786ba3724
import zipfile

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_chat_005_non_utf8_byte_becomes_lone_surrogate(tmp_path):
    zip_path = tmp_path / "ws.zip"
    channels_bytes = b'[{"id": "C1", "name": "launch"}]'
    day_bytes = (
        b'[{"type": "message", "user": "U1", "text": "Ship '
        + b"\xff"
        + b' Friday", "ts": "1740823200.000100"}]'
    )
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("channels.json", channels_bytes)
        zf.writestr("launch/2025-03-01.json", day_bytes)

    conversations = chat_reader.read_slack_export(str(zip_path), "sources/ws.zip")

    messages = []
    for conversation in conversations:
        messages.extend(field(conversation, "messages"))

    assert len(messages) == 1
    assert field(messages[0], "text") == "Ship \udcff Friday"