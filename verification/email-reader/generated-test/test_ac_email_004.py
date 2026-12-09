# hotdocs-criterion: sha256:482c2266ca2c66a4dd1816470bd2382075f9c37c7897f8a3048991fe5107d3ba
import inspect
from pathlib import Path

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EML = (
    b"Message-ID: <a@x>\r\n"
    b"From: ada@example.com\r\n"
    b"Subject: Fwd: FW: Hello\r\n"
    b"MIME-Version: 1.0\r\n"
    b"Content-Type: text/html; charset=utf-8\r\n"
    b"\r\n"
    b"<p>Hi <i>there</i></p>\r\n"
)


def test_ac_email_004_conv_records_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    eml = src_dir / "one.eml"
    eml.write_bytes(EML)

    result = email_reader.read_email(str(eml), "sources/one.eml", repo_root=str(r))

    assert isinstance(result, list)
    assert len(result) == 1
    conv = result[0]
    assert field(conv, "conversation_id") == "<a@x>"
    assert field(conv, "title") == "Hello"

    messages = field(conv, "messages")
    assert len(messages) == 1
    assert field(messages[0], "text") == "Hi there"

    # The conversation type comes from the tool root's own conv-records copy.
    if not isinstance(conv, dict):
        gen = next(
            p for p in Path(email_reader.__file__).resolve().parents if p.name == "gen"
        )
        base = gen / "conv-records"
        expected = {
            (base / "conv_records.py").resolve(),
            (base / "conv_records" / "__init__.py").resolve(),
        }
        conv_file = Path(inspect.getfile(type(conv))).resolve()
        assert conv_file in expected
        assert r not in conv_file.parents