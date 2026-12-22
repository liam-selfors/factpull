# hotdocs-criterion: sha256:20e21c740ab37621829636764ce4a38269dbff6e55b55a62881664686a780a1a
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_leveled_with_blank_and_continuation_lines(tmp_path):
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
    expected_written = [{"time": "2001-03-30 09:14:02,120"}, {}]

    assert field(result, "format") == "leveled"
    assert field(result, "records") == expected_records
    assert field(result, "written") == expected_written
    for got, want in zip(field(result, "records"), expected_records):
        assert list(got.keys()) == list(want.keys())

    expected = log_reader.LogRead(
        format="leveled", records=expected_records, written=expected_written
    )
    assert result == expected


def test_logfmt_majority_with_unparsed_continuation(tmp_path):
    text = "a=1 b=2\n" * 4 + "plain words\n"
    path = write(tmp_path, "mixed.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    last = records[-1]
    assert last == {"log_line": "4", "a": "1", "b": "2", "unparsed": "plain words"}
    assert list(last.keys()) == ["log_line", "a", "b", "unparsed"]


def test_below_half_falls_back_to_lines(tmp_path):
    text = "a=1 b=2\n" * 2 + "plain words\n" * 3
    path = write(tmp_path, "notes.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert len(field(result, "records")) == 5


def test_only_blank_lines_gives_empty_lines_read(tmp_path):
    path = write(tmp_path, "empty.log", "\n  \n")

    result = log_reader.read_log(path)

    assert field(result, "format") == "lines"
    assert field(result, "records") == []
    assert field(result, "written") == []
    assert result == log_reader.LogRead(format="lines", records=[], written=[])