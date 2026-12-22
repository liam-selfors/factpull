# hotdocs-criterion: sha256:3e4fb9a701031f9f8142155f9033d8204f88c900c12d8754122d8ea6f67accd5
"""AC-LOG-004: continuation lines before the first record, and the lines format (R-LOG-003)."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_continuation_before_first_leveled_record_becomes_its_own_record(tmp_path):
    path = tmp_path / "trace.log"
    path.write_bytes(
        b"starting up\n"
        b"2001-03-30 09:14:02 WARN slow quote\n"
        b"2001-03-30 09:14:03 INFO ok\n"
        b"2001-03-30 09:14:04 INFO done\n"
    )

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "message": "starting up"},
        {"log_line": "2", "time": "2001-03-30 09:14:02", "level": "WARN", "message": "slow quote"},
        {"log_line": "3", "time": "2001-03-30 09:14:03", "level": "INFO", "message": "ok"},
        {"log_line": "4", "time": "2001-03-30 09:14:04", "level": "INFO", "message": "done"},
    ]

    assert field(result, "format") == "leveled"
    records = field(result, "records")
    assert [dict(r) for r in records] == expected_records
    # Key order: log_line first, then the fields in order.
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert [dict(w) for w in field(result, "written")] == [{}, {}, {}, {}]

    assert result == log_reader.LogRead(
        format="leveled", records=expected_records, written=[{}, {}, {}, {}]
    )


def test_lines_format_strips_trailing_whitespace_and_replaces_bad_bytes(tmp_path):
    path = tmp_path / "plain.log"
    path.write_bytes(b"first line  \r\n\xff second\r\n")

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "message": "first line"},
        {"log_line": "2", "message": "\ufffd second"},
    ]

    assert field(result, "format") == "lines"
    records = field(result, "records")
    assert [dict(r) for r in records] == expected_records
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert [dict(w) for w in field(result, "written")] == [{}, {}]

    assert result == log_reader.LogRead(
        format="lines", records=expected_records, written=[{}, {}]
    )