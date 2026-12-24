# hotdocs-criterion: sha256:cb8e9bc471baddb7efb0f77b945e17f88ab9e6228e7be4bebc48e14385572e8d
"""AC-TREE-003: read_tree on .xml returns the root element converted per the XML rules (R-TREE-002)."""

import tree_reader


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def _key_orders(value):
    """Collect key orders of every dict nested in value, depth-first."""
    out = []
    if isinstance(value, dict):
        out.append(list(value.keys()))
        for v in value.values():
            out.extend(_key_orders(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(_key_orders(v))
    return out


def test_orders_xml_namespaces_attributes_repeats_and_leaves(tmp_path):
    text = (
        "<?xml version=\"1.0\"?>\n"
        "<o:orders xmlns:o=\"urn:x\"><!-- c --><o:order id=\" 7 \">"
        "<customer> Acme </customer><item sku=\"A1\"/><item sku=\"B2\">two</item>"
        "<memo/></o:order></o:orders>"
    )
    path = _write(tmp_path, "orders.xml", text)

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    expected = {
        "order": {
            "@id": "7",
            "customer": "Acme",
            "item": [{"@sku": "A1"}, {"@sku": "B2", "#text": "two"}],
            "memo": None,
        }
    }
    assert result == expected
    assert _key_orders(result) == _key_orders(expected)


def test_note_xml_own_text_kept_tail_ignored(tmp_path):
    path = _write(tmp_path, "note.xml", "<note lang=\"en\">Hi<b>x</b>tail</note>")

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    expected = {"@lang": "en", "b": "x", "#text": "Hi"}
    assert result == expected
    assert list(result.keys()) == ["@lang", "b", "#text"]


def test_leaf_root_returns_stripped_text(tmp_path):
    path = _write(tmp_path, "one.xml", "<value> 3 </value>")

    result = tree_reader.read_tree(path, repo_root=str(tmp_path))

    assert result == "3"
    assert isinstance(result, str)