# hotdocs-criterion: sha256:2217ddaca5d933a01cd90c10b11a0b38d22c7ba1faed9eb4b149928dab2a34b1
import tree_reader


def test_json_invalid_utf8_byte_becomes_lone_surrogate(tmp_path):
    path = tmp_path / "people.json"
    path.write_bytes(b'[{"name": "Zo\xff"}]')
    result = tree_reader.read_tree(str(path))
    assert result == [{"name": "Zo\udcff"}]


def test_jsonl_invalid_utf8_byte_becomes_lone_surrogate(tmp_path):
    path = tmp_path / "people.jsonl"
    path.write_bytes(b'{"name": "Bo\xff"}\n')
    result = tree_reader.read_tree(str(path))
    assert result == [{"name": "Bo\udcff"}]