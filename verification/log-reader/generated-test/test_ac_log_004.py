# hotdocs-criterion: sha256:6cc375b90d300b118c043d85cf18420fdff2b51d9a0d42e55780347dab0c1c47
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_log_004_leveled_continuation_before_first_record(tmp_path):
    path = tmp_path / "trace.log"
    path.write_bytes(
        b"starting up\n"
        b"2001-03-30 09:14:02 WARN slow quote\n"
        b"2001-03-30 09:14:03 INFO ok\n"
        b"2001-03-30 09:14:04 INFO done\n"
    )

    result = log_reader.read_log(str(path), repo_root=str(tmp_path))

    assert field(result, "format") == "leveled"
    records = field(result, "records")
    assert [dict(r) for r in records] == [
        {"log_line": "1", "message": "starting up"},
        {"log_line": "2", "time": "2001-03-30 09:14:02", "level": "WARN", "message": "slow quote"},
        {"log_line": "3", "time": "2001-03-30 09:14:03", "level": "INFO", "message": "ok"},
        {"log_line": "4", "time": "2001-03-30 09:14:04", "level": "INFO", "message": "done"},
    ]
    assert [list(r.keys()) for r in records] == [
        ["log_line", "message"],
        ["log_line", "time", "level", "message"],
        ["log_line", "time", "level", "message"],
        ["log_line", "time", "level", "message"],
    ]
    assert [dict(w) for w in field(result, "written")] == [{}, {}, {}, {}]

    expected = log_reader.LogRead(
        format="leveled",
        records=[
            {"log_line": "1", "message": "starting up"},
            {"log_line": "2", "time": "2001-03-30 09:14:02", "level": "WARN", "message": "slow quote"},
            {"log_line": "3", "time": "2001-03-30 09:14:03", "level": "INFO", "message": "ok"},
            {"log_line": "4", "time": "2001-03-30 09:14:04", "level": "INFO", "message": "done"},
        ],
        written=[{}, {}, {}, {}],
    )
    assert result == expected


def test_ac_log_004_lines_format_cp1252(tmp_path):
    path = tmp_path / "plain.log"
    path.write_bytes(b"first line  \r\n\xff second\r\n")

    result = log_reader.read_log(str(path), repo_root=str(tmp_path))

    assert field(result, "format") == "lines"
    records = field(result, "records")
    assert [dict(r) for r in records] == [
        {"log_line": "1", "message": "first line"},
        {"log_line": "2", "message": "\u00ff second"},
    ]
    assert [list(r.keys()) for r in records] == [
        ["log_line", "message"],
        ["log_line", "message"],
    ]
    assert [dict(w) for w in field(result, "written")] == [{}, {}]

    expected = log_reader.LogRead(
        format="lines",
        records=[
            {"log_line": "1", "message": "first line"},
            {"log_line": "2", "message": "\u00ff second"},
        ],
        written=[{}, {}],
    )
    assert result == expected