# hotdocs-criterion: sha256:0b943de2ca3a866aa0b76f240918abfeb3818f5d9f37ecbd15094d6528319142
import os

import docx

import document_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_document():
    d = docx.Document()
    d.add_heading("Final design", level=1)
    d.add_paragraph("The case is  plastic.")
    d.add_paragraph("   ")
    rows1 = [["Part", "Choice", ""], ["Case", "plastic", "2"], ["Chip", "regular", ""]]
    t1 = d.add_table(rows=3, cols=3)
    for r, row in enumerate(rows1):
        for c, text in enumerate(row):
            t1.cell(r, c).text = text
    d.add_paragraph("Costs in euro.")
    rows2 = [["only", "", "row"]]
    t2 = d.add_table(rows=1, cols=3)
    for r, row in enumerate(rows2):
        for c, text in enumerate(row):
            t2.cell(r, c).text = text
    return d


def test_ac_doc_003_word_paragraphs_and_tables_in_body_order(tmp_path):
    d = build_document()
    path = os.path.join(str(tmp_path), "spec.docx")
    d.save(path)

    conv = document_reader.read_document(path, "sources/spec.docx")

    assert field(conv, "title") == "spec"

    messages = field(conv, "messages")
    pairs = [(field(m, "location"), field(m, "text")) for m in messages]
    assert pairs == [
        ("paragraph 1", "Final design"),
        ("paragraph 2", "The case is plastic."),
        ("table 1, row 2", "Part: Case; Choice: plastic; column 3: 2"),
        ("table 1, row 3", "Part: Chip; Choice: regular"),
        ("paragraph 3", "Costs in euro."),
        ("table 2, row 1", "only | row"),
    ]

    ids = [field(m, "message_id") for m in messages]
    assert ids == ["sources/spec.docx#" + str(k) for k in range(1, 7)]


def test_ac_doc_003_word_title_from_core_properties(tmp_path):
    d = build_document()
    d.core_properties.title = "Design  Report"
    path = os.path.join(str(tmp_path), "spec2.docx")
    d.save(path)

    conv = document_reader.read_document(path, "sources/spec2.docx")

    assert field(conv, "title") == "Design Report"