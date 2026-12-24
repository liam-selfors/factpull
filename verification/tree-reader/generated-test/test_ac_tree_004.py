# hotdocs-criterion: sha256:d584c209b2c175803380a789967be3938784058da48569c339f167ce46c2054a
import pytest

import tree_reader


def _write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_yaml_extension_is_unsupported(tmp_path):
    path = _write(tmp_path, "data.yaml", "a: 1")
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    assert "unsupported" in str(excinfo.value)


def test_internal_entity_expansion_is_rejected(tmp_path):
    content = (
        '<!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><r>&b;</r>'
    )
    path = _write(tmp_path, "bomb.xml", content)
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    assert "entity" in str(excinfo.value)


def test_external_entity_is_rejected(tmp_path):
    content = (
        '<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
    )
    path = _write(tmp_path, "ext.xml", content)
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    assert "entity" in str(excinfo.value)


def test_malformed_xml_is_invalid(tmp_path):
    path = _write(tmp_path, "broken.xml", "<r><a></r>")
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    assert "invalid XML" in str(excinfo.value)