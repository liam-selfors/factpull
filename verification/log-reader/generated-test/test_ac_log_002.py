# hotdocs-criterion: sha256:96b24470706792dde97df693df616ecb37464b931afab71ab52d44ca039940a3
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _check(result, expected_format, expected_records):
    assert field(result, "format") == expected_format
    records = field(result, "records")
    assert isinstance(records, list)
    assert len(records) == len(expected_records)
    for got, want in zip(records, expected_records):
        assert isinstance(got, dict)
        assert got == want
        assert list(got.keys()) == list(want.keys())
    assert result == log_reader.LogRead(format=expected_format, records=expected_records)


def test_access_log_records(tmp_path):
    content = (
        "10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] \"GET /deals?id=7 HTTP/1.0\" 200 2326 \"-\" \"curl/7\"\n"
        "10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] \"POST /login\" 302 -\n"
    )
    path = tmp_path / "access.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected = [
        {
            "log_line": "1",
            "host": "10.0.0.1",
            "ident": None,
            "user": "frank",
            "time": "10/Oct/2000:13:55:36 -0700",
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
            "time": "10/Oct/2000:13:56:01 -0700",
            "method": "POST",
            "path": "/login",
            "protocol": None,
            "status": "302",
            "size": None,
            "referer": None,
            "agent": None,
        },
    ]
    _check(result, "access", expected)


def test_syslog_records(tmp_path):
    content = (
        "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\n"
        "Mar  3 10:00:00 desk1 cron: job done\n"
    )
    path = tmp_path / "sys.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected = [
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
    _check(result, "syslog", expected)