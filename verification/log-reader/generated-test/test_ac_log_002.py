# hotdocs-criterion: sha256:94bf0fcc30a019220ef5bc213d7c1b73954558c8d7990d7ef6d2ea80b813b0e4
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _check(result, expected_format, expected_records, expected_written):
    assert field(result, "format") == expected_format

    records = list(field(result, "records"))
    assert len(records) == len(expected_records)
    for got, want in zip(records, expected_records):
        got = dict(got)
        assert got == want
        # log_line first, then the format's fields in the table's order
        assert list(got.keys()) == list(want.keys())

    written = list(field(result, "written"))
    assert written == expected_written


def test_access_records_fields_in_order_with_dash_and_unmatched_as_none(tmp_path):
    content = (
        '10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] "GET /deals?id=7 HTTP/1.0" 200 2326 "-" "curl/7"\n'
        '10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] "POST /login" 302 -\n'
    )
    path = tmp_path / "access.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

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

    if not isinstance(result, dict):
        assert result == log_reader.LogRead(
            format="access", records=expected_records, written=expected_written
        )


def test_syslog_records_fields_in_order_with_unmatched_pid_as_none(tmp_path):
    content = (
        "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\n"
        "Mar  3 10:00:00 desk1 cron: job done\n"
    )
    path = tmp_path / "sys.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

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

    if not isinstance(result, dict):
        assert result == log_reader.LogRead(
            format="syslog", records=expected_records, written=expected_written
        )