# AC-DOC-002

Covers: R-DOC-002
Kind: generated-test

The test builds its PDF files with this helper, copied exactly into the
test. Each string of a page is one text line (Helvetica, standard
encoding); `pypdf`'s `extract_text` gives the page's lines joined with
`\n`, and a line `" "` comes back as a line holding one space.

```python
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
```

```gherkin
Given the module document_reader
And a file "plan.pdf" whose bytes are minimal_pdf([
    ["Budget Review", " ", "The budget for the pilot project is", "$40,000 and the board approved it in",
     "March.", "Owners: Ada Lovelace and Bo", "Chen are co-", "operating on the rollout.", " ", "7"],
    ["Risks:", "Supplier delays", "Well-", "Known issue"]], title="Q1  Plan")
When read_document(path, "sources/plan.pdf") is called
Then its title is "Q1 Plan"
And its messages' (location, text) pairs are, in order,
  ("page 1, paragraph 1", "Budget Review"),
  ("page 1, paragraph 2", "The budget for the pilot project is $40,000 and the board approved it in March."),
  ("page 1, paragraph 3", "Owners: Ada Lovelace and Bo Chen are cooperating on the rollout."),
  ("page 2, paragraph 1", "Risks:"),
  ("page 2, paragraph 2", "Supplier delays Well- Known issue")
And its message ids are "sources/plan.pdf#1" to "sources/plan.pdf#5"

Given a file "blank.pdf" whose bytes are minimal_pdf([[]])
When read_document is called on it
Then it raises DocumentReadError whose message contains "blank.pdf" and "no text layer"

Given "plan.pdf" re-written with pypdf.PdfWriter(clone_from=pypdf.PdfReader(path)), encrypted with
  user_password "secret" and owner_password "o", to "locked.pdf"
When read_document is called on "locked.pdf"
Then it raises DocumentReadError whose message contains "locked.pdf"

Given "plan.pdf" re-written the same way, but with user_password "", to "open.pdf"
When read_document is called on "open.pdf"
Then its first message has location "page 1, paragraph 1" and text "Budget Review"
```
