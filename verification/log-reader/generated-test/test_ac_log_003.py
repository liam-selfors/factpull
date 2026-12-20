# hotdocs-criterion: sha256:40fea181084a0d157b70c7020bed8151c3a59951e95917b9679606a6b8439d0a
import log_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_json_records_have_log_line_first_and_literal_values(tmp_path):
    path = tmp_path / "events.log"
    content = (
        '{"log_line": 9, "level": "info", "amount": 1.50, "tags": ["a"]}\n'
        '{"level": "warn"}\n'
    )
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected_records = [
        {"log_line": "1", "level": "info", "amount": "1.50", "tags": ["a"]},
        {"log_line": "2", "level": "warn"},
    ]
    assert field(result, "format") == "json"
    records = field(result, "records")
    assert records == expected_records
    assert [list(r.keys()) for r in records] == [
        ["log_line", "level", "amount", "tags"],
        ["log_line", "level"],
    ]
    assert result == log_reader.LogRead(format="json", records=expected_records)


def test_logfmt_records_are_unquoted_unescaped_and_dedup_keys(tmp_path):
    path = tmp_path / "kv.log"
    line1 = 'at=info msg="deal \\"D-101\\" ok" path=C:\\\\x n='
    line2 = "at=warn msg=slow at=error"
    content = line1 + "\n" + line2 + "\n"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected_records = [
        {
            "log_line": "1",
            "at": "info",
            "msg": 'deal "D-101" ok',
            "path": "C:\\\\x",
            "n": "",
        },
        {"log_line": "2", "at": "error", "msg": "slow"},
    ]
    assert field(result, "format") == "logfmt"
    records = field(result, "records")
    assert records == expected_records
    assert [list(r.keys()) for r in records] == [
        ["log_line", "at", "msg", "path", "n"],
        ["log_line", "at", "msg"],
    ]
    assert result == log_reader.LogRead(format="logfmt", records=expected_records)