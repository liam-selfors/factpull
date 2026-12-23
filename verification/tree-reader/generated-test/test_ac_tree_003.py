# hotdocs-criterion: sha256:ddbff624a8ea7819e8cb38b76089c0b92f24349c8aa62b8f484841e6ce6c7d8c
"""AC-TREE-003: read_tree on an .xml file converts the root element as the
interface's "XML" section states (covers R-TREE-002)."""

import tree_reader


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_orders_xml_namespaces_comments_attributes_repeated_and_empty_children(tmp_path):
    text = (
        '<?xml version="1.0"?>\n'
        '<o:orders xmlns:o="urn:x"><!-- c --><o:order id=" 7 ">'
        "<customer> Acme </customer>"
        '<item sku="A1"/><item sku="B2">two</item>'
        "<memo/></o:order></o:orders>"
    )
    path = _write(tmp_path, "orders.xml", text)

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
    assert isinstance(result["order"]["item"], list)
    assert list(result["order"]["item"][1].keys()) == ["@sku", "#text"]


def test_note_xml_own_text_kept_tail_ignored(tmp_path):
    path = _write(tmp_path, "note.xml", '<note lang="en">Hi<b>x</b>tail</note>')

    result = tree_reader.read_tree(path)

    assert result == {"@lang": "en", "b": "x", "#text": "Hi"}
    assert list(result.keys()) == ["@lang", "b", "#text"]


def test_one_xml_leaf_root_becomes_stripped_text(tmp_path):
    path = _write(tmp_path, "one.xml", "<value> 3 </value>")

    result = tree_reader.read_tree(path)

    assert result == "3"
    assert isinstance(result, str)