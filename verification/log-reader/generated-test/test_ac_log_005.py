# hotdocs-criterion: sha256:9d2be7441a5e133a6fff4ed49c9a9ccba05e13c1979c07dc1a8535c7f0c85518
"""AC-LOG-005: access and leveled times are ISO 8601 in `time`, as written in
`time_text`; invalid and syslog times stay as written (R-LOG-004)."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return log_reader.read_log(str(path))


def _times(result):
    return [
        (field(record, "time"), field(record, "time_text"))
        for record in field(result, "records")
    ]


def test_leveled_times_iso_and_as_written(tmp_path):
    text = (
        "2001-03-30 09:14:02,5+0530 INFO one\n"
        "2001-03-30T09:14:03-0800 INFO two\n"
        "2001-02-30 09:14:04,000 INFO three\n"
    )
    result = _read(tmp_path, "zones.log", text)

    assert field(result, "format") == "leveled"
    assert _times(result) == [
        ("2001-03-30 09:14:02.5+05:30", "2001-03-30 09:14:02,5+0530"),
        ("2001-03-30T09:14:03-08:00", "2001-03-30T09:14:03-0800"),
        ("2001-02-30 09:14:04,000", "2001-02-30 09:14:04,000"),
    ]


def test_access_times_iso_and_invalid_kept(tmp_path):
    text = (
        '10.0.0.1 - - [31/Dec/1999:23:59:59 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [31/Feb/2000:10:00:00 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [10/oct/2000:10:00:00 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [10/Oct/2000:10:00:00 +2400] "GET / HTTP/1.1" 200 5\n'
    )
    result = _read(tmp_path, "web.log", text)

    assert field(result, "format") == "access"
    assert _times(result) == [
        ("1999-12-31T23:59:59+00:00", "31/Dec/1999:23:59:59 +0000"),
        ("31/Feb/2000:10:00:00 +0000", "31/Feb/2000:10:00:00 +0000"),
        ("10/oct/2000:10:00:00 +0000", "10/oct/2000:10:00:00 +0000"),
        ("10/Oct/2000:10:00:00 +2400", "10/Oct/2000:10:00:00 +2400"),
    ]


def test_syslog_time_as_written_without_time_text(tmp_path):
    result = _read(tmp_path, "sys.log", "Mar 30 09:14:02 desk1 cron: done\n")

    records = field(result, "records")
    assert len(records) == 1
    record = records[0]
    assert field(record, "time") == "Mar 30 09:14:02"
    if isinstance(record, dict):
        assert "time_text" not in record
    else:
        assert not hasattr(record, "time_text")