# hotdocs-criterion: sha256:acd5c0f430b014768d2fb9e9b1d889c3dc811dc9ef47281d89bf20d4c6a290f7
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _check(result, expected_format, expected_records):
    assert field(result, "format") == expected_format
    records = list(field(result, "records"))
    assert len(records) == len(expected_records)
    for got, want in zip(records, expected_records):
        got_dict = dict(got)
        assert got_dict == want
        assert list(got_dict.keys()) == list(want.keys())
    assert result == log_reader.LogRead(format=expected_format, records=expected_records)


def test_leveled_continuation_before_first_record(tmp_path):
    path = tmp_path / "trace.log"
    path.write_bytes(
        b"starting up\n"
        b"2001-03-30 09:14:02 WARN slow quote\n"
        b"2001-03-30 09:14:03 INFO ok\n"
        b"2001-03-30 09:14:04 INFO done\n"
    )

    result = log_reader.read_log(str(path))

    _check(
        result,
        "leveled",
        [
            {"log_line": "1", "message": "starting up"},
            {"log_line": "2", "time": "2001-03-30 09:14:02", "level": "WARN", "message": "slow quote"},
            {"log_line": "3", "time": "2001-03-30 09:14:03", "level": "INFO", "message": "ok"},
            {"log_line": "4", "time": "2001-03-30 09:14:04", "level": "INFO", "message": "done"},
        ],
    )


def test_lines_format_strips_and_replaces_undecodable_bytes(tmp_path):
    path = tmp_path / "plain.log"
    path.write_bytes(b"first line  \r\n\xff second\r\n")

    result = log_reader.read_log(str(path))

    _check(
        result,
        "lines",
        [
            {"log_line": "1", "message": "first line"},
            {"log_line": "2", "message": "\ufffd second"},
        ],
    )