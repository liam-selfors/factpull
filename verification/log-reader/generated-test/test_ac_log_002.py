# hotdocs-criterion: sha256:c9f20bcc3063d52b0477210c1be2dad2293727b2d85b88aff1c9bc57a0ee465c
"""AC-LOG-002: read_log returns one record per entry with log_line first and
the Formats-table fields in order, '-' as None in access, unmatched groups as
None."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def _check(result, expected_format, expected_records, expected_written):
    assert field(result, "format") == expected_format
    records = field(result, "records")
    written = field(result, "written")
    assert len(records) == len(expected_records)
    for got, want in zip(records, expected_records):
        assert dict(got) == want
        # Key order: log_line first, then the table's fields in order.
        assert list(got.keys()) == list(want.keys())
    assert [dict(w) for w in written] == expected_written

    expected = log_reader.LogRead(
        format=expected_format,
        records=expected_records,
        written=expected_written,
    )
    assert result == expected


def test_access_log_records(tmp_path):
    text = (
        '10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] "GET /deals?id=7 HTTP/1.0" 200 2326 "-" "curl/7"\n'
        '10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] "POST /login" 302 -\n'
    )
    path = _write(tmp_path, "access.log", text)

    result = log_reader.read_log(path)

    expected_records = [
        {
            "log_line": "1",
            "host": "10.0.0.1",
            "ident": None,
            "user": "frank",
            "time": "2000-10-10T13:55:36-07:00",
            "method": "GET",
            "path": "/deals?id=7",
            "protocol": "HTTP/1.0",
            "status": "200",
            "size": "2326",
            "referer": None,
            "agent": "curl/7",
        },
        {
            "log_line": "2",
            "host": "10.0.0.2",
            "ident": None,
            "user": None,
            "time": "2000-10-10T13:56:01-07:00",
            "method": "POST",
            "path": "/login",
            "protocol": None,
            "status": "302",
            "size": None,
            "referer": None,
            "agent": None,
        },
    ]
    expected_written = [
        {"time": "10/Oct/2000:13:55:36 -0700"},
        {"time": "10/Oct/2000:13:56:01 -0700"},
    ]
    _check(result, "access", expected_records, expected_written)


def test_syslog_records(tmp_path):
    text = (
        "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\n"
        "Mar  3 10:00:00 desk1 cron: job done\n"
    )
    path = _write(tmp_path, "sys.log", text)

    result = log_reader.read_log(path)

    expected_records = [
        {
            "log_line": "1",
            "time": "Mar 30 09:14:02",
            "host": "desk1",
            "program": "pricer",
            "pid": "311",
            "message": "curve loaded",
        },
        {
            "log_line": "2",
            "time": "Mar  3 10:00:00",
            "host": "desk1",
            "program": "cron",
            "pid": None,
            "message": "job done",
        },
    ]
    expected_written = [{}, {}]
    _check(result, "syslog", expected_records, expected_written)