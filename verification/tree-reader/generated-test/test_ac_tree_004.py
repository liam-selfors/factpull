# hotdocs-criterion: sha256:b56df0da0ee5eb63460efb00dd5d139d315752a80d97982402a7c6ca445226ba
import pytest

import tree_reader


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def assert_raises_with(path, fragment):
    with pytest.raises(tree_reader.TreeReadError) as excinfo:
        tree_reader.read_tree(path)
    assert isinstance(excinfo.value, Exception)
    assert fragment in str(excinfo.value)


def test_unsupported_extension(tmp_path):
    path = write(tmp_path, "data.yaml", "a: 1")
    assert_raises_with(path, "unsupported")


def test_internal_entity_declaration_rejected(tmp_path):
    text = '<!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><r>&b;</r>'
    path = write(tmp_path, "bomb.xml", text)
    assert_raises_with(path, "entity")


def test_external_entity_declaration_rejected(tmp_path):
    text = '<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
    path = write(tmp_path, "ext.xml", text)
    assert_raises_with(path, "entity")


def test_malformed_xml(tmp_path):
    path = write(tmp_path, "broken.xml", "<r><a></r>")
    assert_raises_with(path, "invalid XML")