# hotdocs-criterion: sha256:e5a2278a77cce75281feda96ab59ec783c8708506fc5c3d695178a37f76516e9
"""AC-TREE-002: a JSON or JSON Lines parse error raises TreeReadError naming
"invalid JSON" and the 1-based line of the error (R-TREE-001)."""

import pytest

import tree_reader


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_jsonl_parse_error_reports_invalid_json_and_line_2(tmp_path):
    path = _write(tmp_path, "bad.jsonl", "{\"a\": 1}\n{\"a\": }\n")

    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)

    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 2" in message


def test_json_parse_error_reports_invalid_json_and_line_3(tmp_path):
    path = _write(tmp_path, "bad.json", "{\n  \"a\": 1\n  \"b\": 2\n}\n")

    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)

    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 3" in message


def test_tree_read_error_is_an_exception():
    assert issubclass(tree_reader.TreeReadError, Exception)