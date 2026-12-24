# hotdocs-criterion: sha256:89ccf0fb47601b91906820d7b5b9a204f338ea61c2b071156c91eff52c9ba310
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_leveled_continuation_before_first_record(tmp_path):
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
    assert records == expected_records
    for got, want in zip(records, expected_records):
        assert list(got.keys()) == list(want.keys())
    assert field(result, "written") == [{}, {}, {}, {}]

    assert result == log_reader.LogRead(
        format="leveled", records=expected_records, written=[{}, {}, {}, {}]
    )


def test_lines_format_crlf_and_undecodable_byte(tmp_path):
    path = tmp_path / "plain.log"
    path.write_bytes(b"first line  \r\n\xff second\r\n")

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "message": "first line"},
        {"log_line": "2", "message": "\udcff second"},
    ]

    assert field(result, "format") == "lines"
    records = field(result, "records")
    assert records == expected_records
    for got, want in zip(records, expected_records):
        assert list(got.keys()) == list(want.keys())
    assert field(result, "written") == [{}, {}]

    assert result == log_reader.LogRead(
        format="lines", records=expected_records, written=[{}, {}]
    )