# hotdocs-criterion: sha256:dcee3fe779bf14297966c8e06002223e0e1b72bdd554f38e22d4c6ddcf5bf964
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
    assert type(record["id"]) is str
    assert type(record["total"]) is str
    assert record["paid"] is True
    assert record["note"] is None
    assert type(record["tags"][1]) is str


def test_ndjson_uppercase_extension_skips_blank_lines_and_keeps_constants(tmp_path):
    path = tmp_path / "events.NDJSON"
    path.write_bytes('{"a": 1}\n\n  \n{"a": NaN}\n'.encode("utf-8"))

    result = tree_reader.read_tree(str(path))

    assert result == [{"a": "1"}, {"a": "NaN"}]
    assert isinstance(result, list)
    assert type(result[0]["a"]) is str
    assert type(result[1]["a"]) is str