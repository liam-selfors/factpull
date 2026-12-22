# hotdocs-criterion: sha256:e7397d3344355f0135ee11687aebf86178ab5e68a8580c952b5d865ae71d1a38
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _check(result, expected_format, expected_records):
    assert field(result, "format") == expected_format
    records = list(field(result, "records"))
    assert len(records) == len(expected_records)
    for got, want in zip(records, expected_records):
        assert isinstance(got, dict)
        assert list(got.keys()) == list(want.keys())
        assert got == want
    assert records == expected_records
    expected = log_reader.LogRead(format=expected_format, records=expected_records)
    assert result == expected


def test_access_log_records(tmp_path):
    path = tmp_path / "access.log"
    content = (
        '10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] "GET /deals?id=7 HTTP/1.0" 200 2326 "-" "curl/7"\n'
        '10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] "POST /login" 302 -\n'
    )
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected_records = [
        {
            "log_line": "1",
            "host": "10.0.0.1",
            "ident": None,
            "user": "frank",
            "time": "2000-10-10T13:55:36-07:00",
            "time_text": "10/Oct/2000:13:55:36 -0700",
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
            "time_text": "10/Oct/2000:13:56:01 -0700",
            "method": "POST",
            "path": "/login",
            "protocol": None,
            "status": "302",
            "size": None,
            "referer": None,
            "agent": None,
        },
    ]
    _check(result, "access", expected_records)


def test_syslog_records(tmp_path):
    path = tmp_path / "sys.log"
    content = (
        "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\n"
        "Mar  3 10:00:00 desk1 cron: job done\n"
    )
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
    _check(result, "syslog", expected_records)