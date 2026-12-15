# hotdocs-criterion: sha256:8e03315dfc5855768d230803dc6dfcb9d015248e48f362d80d15e1f2430905b5
"""AC-DOC-002: read_document reads a PDF's pages into paragraphs (R-DOC-002)."""

import pypdf
import pytest

import document_reader


def minimal_pdf(pages, title=None):
    objs = []
    n_pages = len(pages)
    kids = " ".join(f"{3 + 2*i} 0 R" for i in range(n_pages))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    font = 3 + 2 * n_pages
    for i, lines in enumerate(pages):
        ops = ["BT", "/F1 12 Tf", "14 TL", "72 720 Td"]
        for line in lines:
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({esc}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode()
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2*i} 0 R /Resources << /Font << /F1 {font} 0 R >> >> >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    info = None
    if title is not None:
        objs.append(f"<< /Title ({title}) >>".encode()); info = len(objs)
    out = bytearray(b"%PDF-1.4\n"); offsets = []
    for k, body in enumerate(objs, 1):
        offsets.append(len(out)); out += f"{k} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for o in offsets: out += f"{o:010d} 00000 n \n".encode()
    trailer = f"<< /Size {len(objs)+1} /Root 1 0 R" + (f" /Info {info} 0 R" if info else "") + " >>"
    out += f"trailer\n{trailer}\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PLAN_PAGES = [
    ["Budget Review", " ", "The budget for the pilot project is", "$40,000 and the board approved it in",
     "March.", "Owners: Ada Lovelace and Bo", "Chen are co-", "operating on the rollout.", " ", "7"],
    ["Risks:", "Supplier delays", "Well-", "Known issue"],
]


@pytest.fixture
def plan_path(tmp_path):
    path = tmp_path / "plan.pdf"
    path.write_bytes(minimal_pdf(PLAN_PAGES, title="Q1  Plan"))
    return path


def test_plan_pdf_title_and_paragraphs(plan_path):
    conv = document_reader.read_document(str(plan_path), "sources/plan.pdf")

    assert field(conv, "title") == "Q1 Plan"

    messages = field(conv, "messages")
    pairs = [(field(m, "location"), field(m, "text")) for m in messages]
    assert pairs == [
        ("page 1, paragraph 1", "Budget Review"),
        ("page 1, paragraph 2", "The budget for the pilot project is $40,000 and the board approved it in March."),
        ("page 1, paragraph 3", "Owners: Ada Lovelace and Bo Chen are cooperating on the rollout."),
        ("page 2, paragraph 1", "Risks:"),
        ("page 2, paragraph 2", "Supplier delays Well- Known issue"),
    ]

    ids = [field(m, "message_id") for m in messages]
    assert ids == ["sources/plan.pdf#" + str(k) for k in range(1, 6)]


def test_blank_pdf_raises_no_text_layer(tmp_path):
    path = tmp_path / "blank.pdf"
    path.write_bytes(minimal_pdf([[]]))

    with pytest.raises(document_reader.DocumentReadError) as excinfo:
        document_reader.read_document(str(path), "sources/blank.pdf")

    message = str(excinfo.value)
    assert "blank.pdf" in message
    assert "no text layer" in message


def _rewrite_encrypted(src, dest, user_password):
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(str(src)))
    writer.encrypt(user_password=user_password, owner_password="o")
    with open(str(dest), "wb") as fh:
        writer.write(fh)


def test_locked_pdf_raises(plan_path, tmp_path):
    locked = tmp_path / "locked.pdf"
    _rewrite_encrypted(plan_path, locked, "secret")

    with pytest.raises(document_reader.DocumentReadError) as excinfo:
        document_reader.read_document(str(locked), "sources/locked.pdf")

    assert "locked.pdf" in str(excinfo.value)


def test_empty_password_encrypted_pdf_opens(plan_path, tmp_path):
    opened = tmp_path / "open.pdf"
    _rewrite_encrypted(plan_path, opened, "")

    conv = document_reader.read_document(str(opened), "sources/open.pdf")

    messages = field(conv, "messages")
    assert len(messages) >= 1
    first = messages[0]
    assert field(first, "location") == "page 1, paragraph 1"
    assert field(first, "text") == "Budget Review"