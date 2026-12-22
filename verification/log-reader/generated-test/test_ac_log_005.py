# hotdocs-criterion: sha256:bb40f956bdf5bc7262991e5ad910599afb8610112cedc813dab74b87b496f452
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return log_reader.read_log(str(path))


def _pairs(result):
    records = field(result, "records")
    written = field(result, "written")
    assert len(records) == len(written)
    return [(field(r, "time"), dict(w)) for r, w in zip(records, written)]


def test_leveled_times_iso_and_written(tmp_path):
    result = _read(
        tmp_path,
        "zones.log",
        "2001-03-30 09:14:02,5+0530 INFO one\n"
        "2001-03-30T09:14:03-0800 INFO two\n"
        "2001-02-30 09:14:04,000 INFO three\n",
    )
    assert field(result, "format") == "leveled"
    assert _pairs(result) == [
        ("2001-03-30 09:14:02.5+05:30", {"time": "2001-03-30 09:14:02,5+0530"}),
        ("2001-03-30T09:14:03-08:00", {"time": "2001-03-30T09:14:03-0800"}),
        ("2001-02-30 09:14:04,000", {}),
    ]


def test_access_times_iso_and_written(tmp_path):
    result = _read(
        tmp_path,
        "web.log",
        '10.0.0.1 - - [31/Dec/1999:23:59:59 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [31/Feb/2000:10:00:00 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [10/oct/2000:10:00:00 +0000] "GET / HTTP/1.1" 200 5\n'
        '10.0.0.1 - - [10/Oct/2000:10:00:00 +2400] "GET / HTTP/1.1" 200 5\n',
    )
    assert field(result, "format") == "access"
    assert _pairs(result) == [
        ("1999-12-31T23:59:59+00:00", {"time": "31/Dec/1999:23:59:59 +0000"}),
        ("31/Feb/2000:10:00:00 +0000", {}),
        ("10/oct/2000:10:00:00 +0000", {}),
        ("10/Oct/2000:10:00:00 +2400", {}),
    ]


def test_syslog_time_stays_as_written(tmp_path):
    result = _read(tmp_path, "sys.log", "Mar 30 09:14:02 desk1 cron: done\n")
    assert field(result, "format") == "syslog"
    records = field(result, "records")
    assert len(records) == 1
    assert field(records[0], "time") == "Mar 30 09:14:02"
    assert [dict(w) for w in field(result, "written")] == [{}]