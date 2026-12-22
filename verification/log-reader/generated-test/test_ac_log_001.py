# hotdocs-criterion: sha256:232fe87549a695586674025a2c5ac9fd08fc7474f062ca569344e9a591c96414
"""AC-LOG-001: read_log decodes, splits lines and detects the format (R-LOG-001)."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_leveled_log_with_blank_line_and_traceback_continuation(tmp_path):
    text = (
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "\n"
        "2001-03-30T09:15:00Z [ERROR] pricing failed\n"
        "Traceback (most recent call last):\n"
        "  File \"x.py\", line 3\n"
    )
    path = write(tmp_path, "app.log", text)

    result = log_reader.read_log(path)

    expected_records = [
        {
            "log_line": "1",
            "time": "2001-03-30 09:14:02.120",
            "time_text": "2001-03-30 09:14:02,120",
            "level": "INFO",
            "message": "deal D-101 approved",
        },
        {
            "log_line": "3",
            "time": "2001-03-30T09:15:00Z",
            "time_text": "2001-03-30T09:15:00Z",
            "level": "ERROR",
            "message": "pricing failed\nTraceback (most recent call last):\n  File \"x.py\", line 3",
        },
    ]
    assert field(result, "format") == "leveled"
    records = [dict(r) for r in field(result, "records")]
    assert records == expected_records
    assert result == log_reader.LogRead(format="leveled", records=expected_records)


def test_mostly_logfmt_lines_detected_as_logfmt_with_unparsed_continuation(tmp_path):
    text = "a=1 b=2\n" * 4 + "plain words\n"
    path = write(tmp_path, "mixed.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    assert len(records) >= 1
    assert dict(records[-1]) == {
        "log_line": "4",
        "a": "1",
        "b": "2",
        "unparsed": "plain words",
    }


def test_minority_logfmt_lines_fall_back_to_lines(tmp_path):
    text = "a=1 b=2\n" * 2 + "plain words\n" * 3
    path = write(tmp_path, "notes.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert len(field(result, "records")) == 5


def test_only_blank_lines_gives_lines_with_no_records(tmp_path):
    path = write(tmp_path, "empty.log", "\n  \n")

    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert list(field(result, "records")) == []
    assert result == log_reader.LogRead(format="lines", records=[])