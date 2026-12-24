# hotdocs-criterion: sha256:aa4f1efe07365c6b71fe6381ec3279c975cdadc2cc40eba453a568b4b6bd14a2
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return log_reader.read_log(str(path), repo_root=str(tmp_path))


def _check_records(records, expected):
    assert len(records) == len(expected)
    for got, want in zip(records, expected):
        if isinstance(got, dict):
            assert list(got.keys()) == list(want.keys())
            assert got == want
        else:
            for key, value in want.items():
                assert field(got, key) == value


def test_ac_log_002_access(tmp_path):
    text = (
        '10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] "GET /deals?id=7 HTTP/1.0" 200 2326 "-" "curl/7"\n'
        '10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] "POST /login" 302 -\n'
    )
    result = _read(tmp_path, "access.log", text)

    assert field(result, "format") == "access"
    expected = [
        {"log_line": "1", "host": "10.0.0.1", "ident": None, "user": "frank",
         "time": "2000-10-10T13:55:36-07:00", "method": "GET", "path": "/deals?id=7",
         "protocol": "HTTP/1.0", "status": "200", "size": "2326",
         "referer": None, "agent": "curl/7"},
        {"log_line": "2", "host": "10.0.0.2", "ident": None, "user": None,
         "time": "2000-10-10T13:56:01-07:00", "method": "POST", "path": "/login",
         "protocol": None, "status": "302", "size": None,
         "referer": None, "agent": None},
    ]
    _check_records(list(field(result, "records")), expected)
    assert list(field(result, "written")) == [
        {"time": "10/Oct/2000:13:55:36 -0700"},
        {"time": "10/Oct/2000:13:56:01 -0700"},
    ]
    assert result == log_reader.LogRead(
        format="access", records=expected,
        written=[{"time": "10/Oct/2000:13:55:36 -0700"},
                 {"time": "10/Oct/2000:13:56:01 -0700"}],
    )


def test_ac_log_002_syslog(tmp_path):
    text = (
        "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\n"
        "Mar  3 10:00:00 desk1 cron: job done\n"
    )
    result = _read(tmp_path, "sys.log", text)

    assert field(result, "format") == "syslog"
    expected = [
        {"log_line": "1", "time": "Mar 30 09:14:02", "host": "desk1",
         "program": "pricer", "pid": "311", "message": "curve loaded"},
        {"log_line": "2", "time": "Mar  3 10:00:00", "host": "desk1",
         "program": "cron", "pid": None, "message": "job done"},
    ]
    _check_records(list(field(result, "records")), expected)
    assert list(field(result, "written")) == [{}, {}]
    assert result == log_reader.LogRead(
        format="syslog", records=expected, written=[{}, {}],
    )