# hotdocs-criterion: sha256:d8285aa256903c41bebf39d7fe9d1606f1b207815e9d9b4dca2e607ad63ffbf6
"""AC-TREE-005: read_tree decodes JSON and JSON Lines text through text-decoder.

Covers: R-TREE-001
"""

import tree_reader


def _write(path, data):
    path.write_bytes(data)
    return str(path)


def test_cp1252_json_file_decodes_as_cp1252(tmp_path):
    data = b'[{"name": "Jos\xe9"}]'
    path = _write(tmp_path / "people.json", data)

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    assert result == [{"name": "Jos\u00e9"}]


def test_utf16_le_jsonl_with_bom_decodes_and_drops_mark(tmp_path):
    text = '{"name": "Jos\u00e9"}\n'
    data = b"\xff\xfe" + text.encode("utf-16-le")
    path = _write(tmp_path / "people.jsonl", data)

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    assert result == [{"name": "Jos\u00e9"}]


def test_damaged_utf8_json_keeps_bad_byte_as_lone_surrogate(tmp_path):
    data = b'[{"a": "caf\xc3\xa9", "b": "x\xff"}]'
    path = _write(tmp_path / "notes.json", data)

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    assert result == [{"a": "caf\u00e9", "b": "x\udcff"}]