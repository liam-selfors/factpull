# hotdocs-criterion: sha256:1d6175277dcaa0980195f7b14aa1faef3ee5d6daaaac1e750cfce0cd2a41fef1
"""AC-LOG-001: read_log decodes, splits lines and detects the format (R-LOG-001)."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def _read(tmp_path, name, text):
    path = _write(tmp_path, name, text)
    return log_reader.read_log(path, repo_root=str(tmp_path))


def test_leveled_with_blank_and_continuation_lines(tmp_path):
    text = (
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "\n"
        "2001-03-30T09:15:00Z [ERROR] pricing failed\n"
        "Traceback (most recent call last):\n"
        '  File "x.py", line 3\n'
    )
    result = _read(tmp_path, "app.log", text)

    expected_records = [
        {
            "log_line": "1",
            "time": "2001-03-30 09:14:02.120",
            "level": "INFO",
            "message": "deal D-101 approved",
        },
        {
            "log_line": "3",
            "time": "2001-03-30T09:15:00Z",
            "level": "ERROR",
            "message": 'pricing failed\nTraceback (most recent call last):\n  File "x.py", line 3',
        },
    ]
    expected_written = [{"time": "2001-03-30 09:14:02,120"}, {}]

    assert field(result, "format") == "leveled"
    records = field(result, "records")
    assert [dict(r) for r in records] == expected_records
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert [dict(w) for w in field(result, "written")] == expected_written

    assert result == log_reader.LogRead(
        format="leveled", records=expected_records, written=expected_written
    )


def test_logfmt_majority_with_unparsed_continuation(tmp_path):
    text = "a=1 b=2\n" * 4 + "plain words\n"
    result = _read(tmp_path, "mixed.log", text)

    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    last = records[-1]
    assert dict(last) == {"log_line": "4", "a": "1", "b": "2", "unparsed": "plain words"}
    assert list(last.keys()) == ["log_line", "a", "b", "unparsed"]


def test_less_than_half_matching_falls_back_to_lines(tmp_path):
    text = "a=1 b=2\n" * 2 + "plain words\n" * 3
    result = _read(tmp_path, "notes.log", text)

    assert field(result, "format") == "lines"
    assert len(field(result, "records")) == 5


def test_only_blank_lines_is_empty_lines_format(tmp_path):
    result = _read(tmp_path, "empty.log", "\n  \n")

    assert field(result, "format") == "lines"
    assert list(field(result, "records")) == []
    assert list(field(result, "written")) == []
    assert result == log_reader.LogRead(format="lines", records=[], written=[])