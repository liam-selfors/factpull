# hotdocs-criterion: sha256:7e151cbe8c56644810573f6836c063efb6b5ee072a64b9042185f971ba0546a1
import pytest

import tree_reader


def _write(path, text):
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_invalid_jsonl_reports_line_2(tmp_path):
    path = _write(tmp_path / "bad.jsonl", "{\"a\": 1}\n{\"a\": }\n")
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 2" in message


def test_invalid_json_reports_line_3(tmp_path):
    path = _write(tmp_path / "bad.json", "{\n  \"a\": 1\n  \"b\": 2\n}\n")
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 3" in message


def test_tree_read_error_is_exception():
    assert issubclass(tree_reader.TreeReadError, Exception)