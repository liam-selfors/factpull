# hotdocs-criterion: sha256:1a06730d572764edd4f008df6e1b8340a0cca1d3806415950d0d37dee8c6135a
import pytest

import tree_reader


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_jsonl_parse_error_reports_invalid_json_and_line_2(tmp_path):
    path = _write(tmp_path, "bad.jsonl", '{"a": 1}\n{"a": }\n')
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path, repo_root=str(tmp_path))
    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 2" in message


def test_json_parse_error_reports_invalid_json_and_line_3(tmp_path):
    path = _write(tmp_path, "bad.json", '{\n  "a": 1\n  "b": 2\n}\n')
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path, repo_root=str(tmp_path))
    message = str(excinfo.value)
    assert "invalid JSON" in message
    assert "line 3" in message