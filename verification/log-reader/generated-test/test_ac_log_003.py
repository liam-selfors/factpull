# hotdocs-criterion: sha256:6472063d82c5963a3cc9a7fd4fbb03ada63041bf2cee65c3456e2ef1d7ae1c6c
"""AC-LOG-003 (covers R-LOG-002): read_log returns one record per entry,
log_line first, JSON scalars as literal text, logfmt values unquoted and
unescaped, a repeated logfmt key keeping its first position and last value."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_json_records_have_log_line_first_and_literal_scalars(tmp_path):
    text = (
        '{"log_line": 9, "level": "info", "amount": 1.50, "tags": ["a"]}\n'
        '{"level": "warn"}\n'
    )
    path = _write(tmp_path, "events.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "json"
    records = field(result, "records")
    expected = [
        {"log_line": "1", "level": "info", "amount": "1.50", "tags": ["a"]},
        {"log_line": "2", "level": "warn"},
    ]
    assert records == expected
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected]
    assert field(result, "written") == [{}, {}]


def test_logfmt_records_are_unquoted_unescaped_and_keep_first_key_position(tmp_path):
    text = (
        'at=info msg="deal \\"D-101\\" ok" path=C:\\\\x n=\n'
        'at=warn msg=slow at=error\n'
    )
    path = _write(tmp_path, "kv.log", text)

    result = log_reader.read_log(path)

    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    expected = [
        {
            "log_line": "1",
            "at": "info",
            "msg": 'deal "D-101" ok',
            "path": "C:\\\\x",
            "n": "",
        },
        {"log_line": "2", "at": "error", "msg": "slow"},
    ]
    assert records == expected
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected]
    assert field(result, "written") == [{}, {}]