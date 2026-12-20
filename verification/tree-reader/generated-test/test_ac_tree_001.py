# hotdocs-criterion: sha256:669bd02e3d027b69835d569653cb155422b7796377bb4cc01b7e5d3db985b8e9
import tree_reader


def test_json_with_bom_returns_literal_number_text(tmp_path):
    path = tmp_path / "orders.json"
    text = '[{"id": 7, "total": 1.10, "paid": true, "note": null, "tags": ["a", 2]}]'
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))

    result = tree_reader.read_tree(str(path))

    assert result == [
        {"id": "7", "total": "1.10", "paid": True, "note": None, "tags": ["a", "2"]}
    ]
    record = result[0]
    assert record["id"] == "7" and isinstance(record["id"], str)
    assert record["total"] == "1.10" and isinstance(record["total"], str)
    assert record["paid"] is True
    assert record["note"] is None
    assert record["tags"][1] == "2" and isinstance(record["tags"][1], str)


def test_ndjson_uppercase_extension_skips_blank_lines_and_keeps_constants(tmp_path):
    path = tmp_path / "events.NDJSON"
    path.write_bytes('{"a": 1}\n\n  \n{"a": NaN}\n'.encode("utf-8"))

    result = tree_reader.read_tree(str(path))

    assert result == [{"a": "1"}, {"a": "NaN"}]
    assert isinstance(result, list)
    assert isinstance(result[0]["a"], str)
    assert isinstance(result[1]["a"], str)