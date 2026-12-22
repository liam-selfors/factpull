# hotdocs-criterion: sha256:41a7b58c832117fa9a57fbdd871cb8320c484035a26eedeeccf5c5b5008d45fd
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
        # log_line first, then the fields in order
        assert list(got.keys()) == list(want.keys())
    assert result == log_reader.LogRead(format=expected_format, records=expected_records)


def test_ac_log_003_json_records(tmp_path):
    content = (
        '{"log_line": 9, "level": "info", "amount": 1.50, "tags": ["a"]}\n'
        '{"level": "warn"}\n'
    )
    path = tmp_path / "events.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected = [
        {"log_line": "1", "level": "info", "amount": "1.50", "tags": ["a"]},
        {"log_line": "2", "level": "warn"},
    ]
    _check(result, "json", expected)


def test_ac_log_003_logfmt_records(tmp_path):
    line1 = 'at=info msg="deal \\"D-101\\" ok" path=C:\\\\x n='
    line2 = "at=warn msg=slow at=error"
    content = line1 + "\n" + line2 + "\n"
    # Sanity on the fixture text itself
    assert line1 == "at=info msg=" + '"' + "deal " + "\\" + '"' + "D-101" + "\\" + '"' + " ok" + '"' + " path=C:" + "\\" + "\\" + "x n="
    path = tmp_path / "kv.log"
    path.write_bytes(content.encode("utf-8"))

    result = log_reader.read_log(str(path))

    expected = [
        {
            "log_line": "1",
            "at": "info",
            "msg": 'deal "D-101" ok',
            "path": "C:" + "\\" + "\\" + "x",
            "n": "",
        },
        {"log_line": "2", "at": "error", "msg": "slow"},
    ]
    _check(result, "logfmt", expected)