# hotdocs-criterion: sha256:00639e3e48cd7f4d857bab36df483d7c89fdb220d452bd0159637f8ba013bff4
"""AC-TDEC-001: decode chooses the encoding and decodes the bytes per the rule (R-TDEC-001)."""

import pytest

import text_decoder


ROWS = [
    (b"Jos\xc3\xa9 owns it\n", "Jos\u00e9 owns it\n", "utf-8"),
    (b"\xef\xbb\xbfJos\xc3\xa9", "Jos\u00e9", "utf-8"),
    (b"\xff\xfeJ\x00o\x00s\x00\xe9\x00", "Jos\u00e9", "utf-16-le"),
    (b"\xfe\xff\x00J\x00o\x00s\x00\xe9", "Jos\u00e9", "utf-16-be"),
    (b"\xff\xfeA\x00\x00\xd8B\x00C", "A\ud800B\udc43", "utf-16-le"),
    (b"J\x00o\x00s\x00\xe9\x00 \x00i\x00t\x00", "Jos\u00e9 it", "utf-16-le"),
    (b"\x00J\x00o\x00s\x00\xe9\x00 \x00i\x00t", "Jos\u00e9 it", "utf-16-be"),
    (b"J\x00o\x00", "J\x00o\x00", "utf-8"),
    (b"Jos\xe9 owns it\n", "Jos\u00e9 owns it\n", "cp1252"),
    (b"Bruno Reni\xe9", "Bruno Reni\u00e9", "cp1252"),
    (b"Price \x80 5, ok \x81", "Price \u20ac 5, ok \udc81", "cp1252"),
    (b"half emoji \xf0\x9f", "half emoji \udcf0\udc9f", "utf-8"),
    (b"caf\xc3\xa9 and Jos\xc3", "caf\u00e9 and Jos\udcc3", "utf-8"),
    (b"caf\xc3\xa9 cr\xc3\xa8me \xff end", "caf\u00e9 cr\u00e8me \udcff end", "utf-8"),
    (b"caf\xc3\xa9 \xff\xfe end", "caf\u00c3\u00a9 \u00ff\u00fe end", "cp1252"),
]


@pytest.mark.parametrize(
    "data, text, encoding",
    ROWS,
    ids=[repr(row[0]) for row in ROWS],
)
def test_decode_returns_text_and_records_encoding(data, text, encoding):
    text_decoder.reset_reads()

    result = text_decoder.decode(data, "f")

    assert result == text, "decoded text mismatch for " + repr(data) + ": got " + repr(result)

    records = text_decoder.reads()
    if encoding == "utf-8":
        assert records == [], (
            "utf-8 decode must record nothing for " + repr(data) + ": got " + repr(records)
        )
    else:
        assert len(records) == 1, (
            "expected exactly one record for " + repr(data) + ": got " + repr(records)
        )
        assert records[-1][2] == encoding, (
            "recorded encoding mismatch for " + repr(data) + ": got " + repr(records[-1])
        )
        assert records[-1][0] == "f"
        assert records[-1][1] is None