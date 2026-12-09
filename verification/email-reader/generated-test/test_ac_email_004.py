# hotdocs-criterion: sha256:6a3936e711a3c87e0f87815cfa3e4390d7f6a6da203e3cf60d11313f2653e396
import inspect
import os
from pathlib import Path

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_eml(path):
    content = (
        "Message-ID: <a@x>\r\n"
        "From: ada@example.com\r\n"
        "To: bo@example.com\r\n"
        "Subject: Fwd: FW: Hello\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "Content-Transfer-Encoding: 7bit\r\n"
        "\r\n"
        "<p>Hi <i>there</i></p>\r\n"
    )
    path.write_bytes(content.encode("utf-8"))


def test_ac_email_004_conv_records_loaded_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    eml = src_dir / "one.eml"
    _write_eml(eml)

    # Precondition: r is empty and has no gen subdirectory.
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    result = email_reader.read_email(str(eml), "sources/one.eml", repo_root=str(r))

    assert isinstance(result, list)
    assert len(result) == 1
    conv = result[0]
    assert field(conv, "conversation_id") == "<a@x>"
    assert field(conv, "title") == "Hello"
    messages = field(conv, "messages")
    assert len(messages) == 1
    assert field(messages[0], "text") == "Hi there"

    # r must still have no gen directory: nothing was loaded from there.
    assert not (r / "gen").exists()

    # When the conversation is a class instance, its class comes from the
    # tool root's copy of conv-records (the parent of the gen directory
    # holding email_reader.py).
    if not isinstance(conv, dict):
        gen = next(
            p for p in Path(email_reader.__file__).resolve().parents if p.name == "gen"
        )
        base = (gen / "conv-records").resolve()
        expected = {
            os.path.normcase(str((base / "conv_records.py").resolve())),
            os.path.normcase(str((base / "conv_records" / "__init__.py").resolve())),
        }
        class_file = inspect.getfile(type(conv))
        assert os.path.normcase(str(Path(class_file).resolve())) in expected