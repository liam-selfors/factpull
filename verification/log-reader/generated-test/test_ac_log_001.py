# hotdocs-criterion: sha256:ebc20e5518e7e02a4c091ac80ceb4ec1eb860c71d65861392b38584f0948a4c7
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_leveled_with_blank_and_continuations(tmp_path):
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
            "time": "2001-03-30 09:14:02,120",
            "level": "INFO",
            "message": "deal D-101 approved",
        },
        {
            "log_line": "3",
            "time": "2001-03-30T09:15:00Z",
            "level": "ERROR",
            "message": "pricing failed\nTraceback (most recent call last):\n  File \"x.py\", line 3",
        },
    ]

    assert field(result, "format") == "leveled"
    records = field(result, "records")
    assert records == expected_records
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert result == log_reader.LogRead(format="leveled", records=expected_records)


def test_logfmt_majority_with_unparsed_continuation(tmp_path):
    text = "a=1 b=2\n" * 4 + "plain words\n"
    path = write(tmp_path, "mixed.log", text)
    result = log_reader.read_log(path)

    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    last = records[-1]
    expected = {"log_line": "4", "a": "1", "b": "2", "unparsed": "plain words"}
    assert last == expected
    assert list(last.keys()) == list(expected.keys())


def test_lines_when_no_format_reaches_half(tmp_path):
    text = "a=1 b=2\n" * 2 + "plain words\n" * 3
    path = write(tmp_path, "notes.log", text)
    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert len(field(result, "records")) == 5


def test_blank_only_file_is_lines_with_no_records(tmp_path):
    path = write(tmp_path, "empty.log", "\n  \n")
    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert field(result, "records") == []
    assert result == log_reader.LogRead(format="lines", records=[])