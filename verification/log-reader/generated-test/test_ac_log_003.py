# hotdocs-criterion: sha256:f6b4ba17747354ea61f908a14c8612351901f5d3afe6fac13342ef03fa521ab9
"""AC-LOG-003 (covers R-LOG-002): read_log returns one record per entry with
log_line first and the format's fields in order; JSON scalars keep their
literal text; logfmt values are unquoted and unescaped, and a repeated key
keeps its first position and its last value."""

import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_json_records_have_log_line_first_and_literal_scalars(tmp_path):
    text = (
        "{\"log_line\": 9, \"level\": \"info\", \"amount\": 1.50, \"tags\": [\"a\"]}\n"
        "{\"level\": \"warn\"}\n"
    )
    path = _write(tmp_path, "events.log", text)

    result = log_reader.read_log(path)

    expected_records = [
        {"log_line": "1", "level": "info", "amount": "1.50", "tags": ["a"]},
        {"log_line": "2", "level": "warn"},
    ]
    assert field(result, "format") == "json"
    records = field(result, "records")
    assert records == expected_records
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert field(result, "written") == [{}, {}]
    assert result == log_reader.LogRead(
        format="json", records=expected_records, written=[{}, {}]
    )


def test_logfmt_records_are_unquoted_unescaped_and_dedup_keys(tmp_path):
    text = (
        "at=info msg=\"deal \\\"D-101\\\" ok\" path=C:\\\\x n=\n"
        "at=warn msg=slow at=error\n"
    )
    path = _write(tmp_path, "kv.log", text)

    result = log_reader.read_log(path)

    expected_records = [
        {"log_line": "1", "at": "info", "msg": "deal \"D-101\" ok", "path": "C:\\\\x", "n": ""},
        {"log_line": "2", "at": "error", "msg": "slow"},
    ]
    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    assert records == expected_records
    assert [list(r.keys()) for r in records] == [list(r.keys()) for r in expected_records]
    assert field(result, "written") == [{}, {}]
    assert result == log_reader.LogRead(
        format="logfmt", records=expected_records, written=[{}, {}]
    )