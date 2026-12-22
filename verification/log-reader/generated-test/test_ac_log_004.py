# hotdocs-criterion: sha256:7837ae26d914abf478b49cef40200ef1f70298744328287cc9e1e57460e41e04
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_records(actual_records, expected_records):
    actual_list = list(actual_records)
    assert len(actual_list) == len(expected_records)
    for actual, expected in zip(actual_list, expected_records):
        assert dict(actual) == expected
        assert list(dict(actual).keys()) == list(expected.keys())


def test_ac_log_004_leveled_continuation_before_first_record(tmp_path):
    path = tmp_path / "trace.log"
    path.write_bytes(
        (
            "starting up\n"
            "2001-03-30 09:14:02 WARN slow quote\n"
            "2001-03-30 09:14:03 INFO ok\n"
            "2001-03-30 09:14:04 INFO done\n"
        ).encode("utf-8")
    )

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "message": "starting up"},
        {
            "log_line": "2",
            "time": "2001-03-30 09:14:02",
            "time_text": "2001-03-30 09:14:02",
            "level": "WARN",
            "message": "slow quote",
        },
        {
            "log_line": "3",
            "time": "2001-03-30 09:14:03",
            "time_text": "2001-03-30 09:14:03",
            "level": "INFO",
            "message": "ok",
        },
        {
            "log_line": "4",
            "time": "2001-03-30 09:14:04",
            "time_text": "2001-03-30 09:14:04",
            "level": "INFO",
            "message": "done",
        },
    ]

    assert field(result, "format") == "leveled"
    _assert_records(field(result, "records"), expected_records)
    assert result == log_reader.LogRead(format="leveled", records=expected_records)


def test_ac_log_004_lines_format_crlf_and_undecodable_bytes(tmp_path):
    path = tmp_path / "plain.log"
    path.write_bytes(b"first line  \r\n\xff second\r\n")

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "message": "first line"},
        {"log_line": "2", "message": "\ufffd second"},
    ]

    assert field(result, "format") == "lines"
    _assert_records(field(result, "records"), expected_records)
    assert result == log_reader.LogRead(format="lines", records=expected_records)