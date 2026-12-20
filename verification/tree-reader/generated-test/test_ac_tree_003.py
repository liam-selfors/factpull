# hotdocs-criterion: sha256:6987ac33ef21406f82a97c3aef714c7b94476cfbb8ac1f530764f0961745dd5c
"""AC-TREE-003: read_tree converts an XML root element per the interface's XML rules."""

import tree_reader


ORDERS_XML = (
    '<?xml version="1.0"?>\n'
    '<o:orders xmlns:o="urn:x"><!-- c --><o:order id=" 7 ">'
    "<customer> Acme </customer>"
    '<item sku="A1"/><item sku="B2">two</item>'
    "<memo/></o:order></o:orders>"
)

NOTE_XML = '<note lang="en">Hi<b>x</b>tail</note>'

ONE_XML = "<value> 3 </value>"


def _write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_orders_xml_namespaces_attributes_repeated_children_and_empty_leaf(tmp_path):
    path = _write(tmp_path, "orders.xml", ORDERS_XML)

    result = tree_reader.read_tree(path)

    expected = {
        "order": {
            "@id": "7",
            "customer": "Acme",
            "item": [{"@sku": "A1"}, {"@sku": "B2", "#text": "two"}],
            "memo": None,
        }
    }
    assert result == expected
    assert list(result.keys()) == ["order"]
    assert list(result["order"].keys()) == ["@id", "customer", "item", "memo"]
    assert list(result["order"]["item"][1].keys()) == ["@sku", "#text"]


def test_note_xml_own_text_kept_and_tail_ignored(tmp_path):
    path = _write(tmp_path, "note.xml", NOTE_XML)

    result = tree_reader.read_tree(path)

    assert result == {"@lang": "en", "b": "x", "#text": "Hi"}
    assert list(result.keys()) == ["@lang", "b", "#text"]


def test_leaf_root_returns_stripped_text(tmp_path):
    path = _write(tmp_path, "one.xml", ONE_XML)

    result = tree_reader.read_tree(path)

    assert result == "3"
    assert isinstance(result, str)