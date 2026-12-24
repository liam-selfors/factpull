# hotdocs-criterion: sha256:f078f78fea7662dc2399c2ce754d94aa89b7d8f7175c7469092c236bb60ca2bd
"""AC-TREE-001: read_tree parses JSON and JSON Lines with numbers and constants kept as literal text."""

import tree_reader


def test_json_with_bom_numbers_as_literal_text(tmp_path):
    path = tmp_path / "orders.json"
    body = '[{"id": 7, "total": 1.10, "paid": true, "note": null, "tags": ["a", 2]}]'
    path.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))

    result = tree_reader.read_tree(str(path), repo_root=str(tmp_path))

    assert result == [
        {"id": "7", "total": "1.10", "paid": True, "note": None, "tags": ["a", "2"]}
    ]
    record = result[0]
    assert record["paid"] is True
    assert record["note"] is None
    assert isinstance(record["id"], str)
    assert isinstance(record["total"], str)
    assert isinstance(record["tags"][1], str)


def test_ndjson_uppercase_extension_skips_blank_lines_and_keeps_nan_text(tmp_path):
    path = tmp_path / "events.NDJSON"
    path.write_bytes('{"a": 1}\n\n  \n{"a": NaN}\n'.encode("utf-8"))

    result = tree_reader.read_tree(str(path), repo_root=str(tmp_path))

    assert result == [{"a": "1"}, {"a": "NaN"}]
    assert isinstance(result[0]["a"], str)
    assert isinstance(result[1]["a"], str)