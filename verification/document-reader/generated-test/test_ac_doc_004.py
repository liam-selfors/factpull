# hotdocs-criterion: sha256:629ab2419283820258352dd3b3ddaacde1b4da2dcc92fd55837596a8607797a4
import document_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PAGE_HTML = (
    "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><style>p{}</style></head>\n"
    "<body><nav><p>Home</p></nav><h1>Remote  control</h1>\n"
    "<div class=\"intro\">Made by <b>Real Reactions</b><!-- draft --></div>\n"
    "<p hidden>secret</p><p aria-hidden=\"true\">also hidden</p>\n"
    "<ul><li>Case: plastic<ul><li>yellow</li></ul></li><li>Chip:<br>regular</li></ul>\n"
    "<table><tr><th>Part</th><th>Cost</th></tr><tr><td>Case</td><td>2 <table><tr><td>inner</td></tr></table></td></tr><tr><td></td><td></td></tr></table>\n"
    "<script>var x=1;</script><footer><p>Contact us</p></footer>\n"
    "<div><div>Total: 12.5 euro</div></div>\n"
    "</body></html>\n"
)

BOX_HTML = (
    "<title>Box</title><table><tr><th colspan=\"2\">Ada</th></tr>"
    "<tr><th>Born</th><td>1815</td></tr></table>"
)


def pairs(conversation):
    return [
        (field(m, "location"), field(m, "text"))
        for m in field(conversation, "messages")
    ]


def test_html_page_blocks_and_tables(tmp_path):
    path = tmp_path / "page.html"
    path.write_bytes(PAGE_HTML.encode("utf-8"))

    conv = document_reader.read_document(str(path), "sources/page.html")

    assert field(conv, "title") == "Remote control"
    assert pairs(conv) == [
        ("paragraph 1", "Remote control"),
        ("paragraph 2", "Made by Real Reactions"),
        ("paragraph 3", "Case: plastic"),
        ("paragraph 4", "yellow"),
        ("paragraph 5", "Chip: regular"),
        ("table 1, row 2", "Part: Case; Cost: 2"),
        ("table 2, row 1", "inner"),
        ("paragraph 6", "Total: 12.5 euro"),
    ]


def test_html_table_with_single_header_cell_row(tmp_path):
    path = tmp_path / "box.html"
    path.write_bytes(BOX_HTML.encode("utf-8"))

    conv = document_reader.read_document(str(path), "box.html")

    assert pairs(conv) == [
        ("table 1, row 1", "Ada"),
        ("table 1, row 2", "Born | 1815"),
    ]