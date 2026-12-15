# hotdocs-criterion: sha256:24ecb041e79686988997ca247c44839c8c112d64307b24ffbf7f3ab785e65a4a
"""AC-DOC-005: PDF lines are grouped into paragraphs by the 0.7 * L rule.

Covers: R-DOC-002
"""

import document_reader


def minimal_pdf(pages):
    """Build a minimal, valid PDF whose page k shows the lines pages[k],
    one per text line, top to bottom, in the standard Helvetica font."""

    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects = []  # list of bytes bodies; object number = index + 1
    n_pages = len(pages)
    page_ids = [4 + 2 * i for i in range(n_pages)]
    kids = " ".join(str(pid) + " 0 R" for pid in page_ids)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        ("<< /Type /Pages /Kids [" + kids + "] /Count " + str(n_pages) + " >>").encode("latin-1")
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for i, lines in enumerate(pages):
        content = ""
        for j, line in enumerate(lines):
            y = 720 - 20 * j
            content += "BT /F1 12 Tf 72 " + str(y) + " Td (" + esc(line) + ") Tj ET\n"
        content_bytes = content.encode("latin-1")
        page = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 3 0 R >> >> "
            "/Contents " + str(page_ids[i] + 1) + " 0 R >>"
        ).encode("latin-1")
        stream = (
            ("<< /Length " + str(len(content_bytes)) + " >>\nstream\n").encode("latin-1")
            + content_bytes
            + b"\nendstream"
        )
        objects.append(page)
        objects.append(stream)

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += (str(num) + " 0 obj\n").encode("latin-1")
        out += body
        out += b"\nendobj\n"

    xref_pos = len(out)
    out += ("xref\n0 " + str(len(objects) + 1) + "\n").encode("latin-1")
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += (str(off).zfill(10) + " 00000 n \n").encode("latin-1")
    out += (
        "trailer\n<< /Size " + str(len(objects) + 1) + " /Root 1 0 R >>\n"
        "startxref\n" + str(xref_pos) + "\n%%EOF\n"
    ).encode("latin-1")
    return bytes(out)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_pdf_paragraph_grouping_by_relative_line_length(tmp_path):
    data = minimal_pdf([
        ["Twenty characters ok", "Fourteen char.", "next line", "Thirteen chr.", "last"],
        ["A question?", "In 2020-", "later we said hi!", "x"],
    ])
    path = tmp_path / "p3.pdf"
    path.write_bytes(data)

    conv = document_reader.read_document(str(path), "p3.pdf")

    assert field(conv, "title") == "p3"

    pairs = [(field(m, "location"), field(m, "text")) for m in field(conv, "messages")]
    assert pairs == [
        ("page 1, paragraph 1", "Twenty characters ok Fourteen char. next line Thirteen chr."),
        ("page 1, paragraph 2", "last"),
        ("page 2, paragraph 1", "A question?"),
        ("page 2, paragraph 2", "In 2020- later we said hi! x"),
    ]