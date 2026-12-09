# hotdocs-criterion: sha256:b837a568d3c887de6392bde13d361b1a88eb78e2e19b36a330248dcc71bb7c25
import os

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_conv_records_loaded_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    # r: an empty temporary directory with no gen subdirectory
    r = tmp_path / "r"
    r.mkdir()
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    # The .eml file lives outside r so r stays empty.
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    eml_path = src_dir / "one.eml"
    content = (
        "Message-ID: <a@x>\r\n"
        "From: ada@example.com\r\n"
        "Subject: Fwd: FW: Hello\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "Content-Transfer-Encoding: 7bit\r\n"
        "\r\n"
        "<p>Hi <i>there</i></p>\r\n"
    )
    eml_path.write_bytes(content.encode("utf-8"))

    result = email_reader.read_email(str(eml_path), "sources/one.eml", repo_root=str(r))

    assert isinstance(result, list)
    assert len(result) == 1
    conv = result[0]
    assert field(conv, "conversation_id") == "<a@x>"
    assert field(conv, "title") == "Hello"

    messages = field(conv, "messages")
    assert len(messages) == 1
    assert field(messages[0], "text") == "Hi there"

    # Loading from the tool root must not have created anything under r.
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []