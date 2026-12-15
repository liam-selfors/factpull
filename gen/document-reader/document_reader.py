"""Document reader: PDF, Word and HTML files into conversations of medium "document"."""

import importlib.util
import os
import sys

PARTICIPANT_NAME = "document"
BLOCK_TAGS = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "pre", "blockquote", "dt", "dd", "figcaption", "caption")
SKIP_TAGS = ("script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form", "button", "svg", "iframe", "head")

_DEP_MODULE = "conv_records"
_DEP_SLUG = "conv-records"


class DocumentReadError(Exception):
    pass


def collapse(text):
    return " ".join(text.split())


# ---------------------------------------------------------------- dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load_conv_records(repo_root):
    directory = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    file_path = os.path.join(directory, _DEP_MODULE + ".py")
    existing = sys.modules.get(_DEP_MODULE)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == os.path.realpath(file_path):
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- tables


def _table_blocks(t, rows, first_row_all_headers):
    cells = [[collapse(c) for c in row] for row in rows]
    header = None
    if len(cells) >= 2 and len(cells[0]) >= 2 and first_row_all_headers:
        header = cells[0]
    blocks = []
    for r, row in enumerate(cells, 1):
        if header is not None:
            if r == 1:
                continue
            text = "; ".join(
                f"{header[i] if i < len(header) and header[i] else f'column {i + 1}'}: {value}"
                for i, value in enumerate(row)
                if value
            )
        else:
            text = " | ".join(value for value in row if value)
        if text:
            blocks.append((f"table {t}, row {r}", text))
    return blocks


# ---------------------------------------------------------------- PDF


def _join_lines(lines):
    text = lines[0]
    for nxt in lines[1:]:
        if text.endswith("-") and text[-2:-1].isalpha() and nxt[0].islower():
            text = text[:-1] + nxt
        else:
            text = text + " " + nxt
    return collapse(text)


def _page_paragraphs(raw):
    lines = [line.strip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    longest = max(len(line) for line in lines)
    paragraphs = []
    current = None
    for line in lines:
        if not line:
            if current:
                paragraphs.append(current)
            current = None
            continue
        if current is None:
            current = []
        current.append(line)
        if line[-1] in ".!?:" and len(line) < 0.7 * longest:
            paragraphs.append(current)
            current = None
    if current:
        paragraphs.append(current)
    texts = [_join_lines(p) for p in paragraphs]
    return [text for text in texts if not text.isdigit()]


def _read_pdf(path):
    import pypdf

    reader = pypdf.PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise DocumentReadError(f"encrypted PDF does not open with the empty password: {path}")
    title = reader.metadata.title if reader.metadata is not None else None
    blocks = []
    for n, page in enumerate(reader.pages, 1):
        raw = page.extract_text() or ""
        for m, text in enumerate(_page_paragraphs(raw), 1):
            blocks.append((f"page {n}, paragraph {m}", text))
    return title, blocks


# ---------------------------------------------------------------- Word


def _read_docx(path):
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(path)
    title = document.core_properties.title
    blocks = []
    m = 0
    t = 0
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            text = collapse(Paragraph(child, document).text)
            if text:
                m += 1
                blocks.append((f"paragraph {m}", text))
        elif child.tag == qn("w:tbl"):
            t += 1
            rows = [[cell.text for cell in row.cells] for row in Table(child, document).rows]
            blocks.extend(_table_blocks(t, rows, True))
    return title, blocks


# ---------------------------------------------------------------- HTML


def _html_text(element, skip):
    from bs4 import Tag
    from bs4.element import PreformattedString

    parts = []
    for child in element.children:
        if isinstance(child, Tag):
            if child.name == "br":
                parts.append(" ")
            elif not skip(child):
                parts.append(_html_text(child, skip))
        elif not isinstance(child, PreformattedString):
            parts.append(str(child))
    return "".join(parts)


def _is_text_block(element):
    if element.find_parent("table") is not None:
        return False
    if element.name in BLOCK_TAGS:
        return True
    return element.name == "div" and element.find(["div", "table", *BLOCK_TAGS]) is None


def _skip_in_block(element):
    return element.name == "table" or _is_text_block(element)


def _skip_in_cell(element):
    return element.name == "table"


def _html_table(table, t):
    rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
    row_cells = [tr.find_all(["th", "td"], recursive=False) for tr in rows]
    first_all_th = bool(row_cells) and all(cell.name == "th" for cell in row_cells[0])
    texts = [[_html_text(cell, _skip_in_cell) for cell in cells] for cells in row_cells]
    return _table_blocks(t, texts, first_all_th)


def _read_html(path):
    from bs4 import BeautifulSoup

    with open(path, "rb") as handle:
        data = handle.read()
    soup = BeautifulSoup(data, "html.parser")

    title_el = soup.find("title")
    title = collapse(title_el.get_text()) if title_el is not None else ""
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text() if h1 is not None else None

    for element in soup.find_all(
        lambda tag: tag.name in SKIP_TAGS or tag.has_attr("hidden") or tag.get("aria-hidden") == "true"
    ):
        element.extract()

    blocks = []
    m = 0
    t = 0
    for element in soup.find_all(True):
        if element.name == "table":
            t += 1
            blocks.extend(_html_table(element, t))
        elif _is_text_block(element):
            text = collapse(_html_text(element, _skip_in_block))
            if text:
                m += 1
                blocks.append((f"paragraph {m}", text))
    return title, blocks


# ---------------------------------------------------------------- entry point

_READERS = {".pdf": _read_pdf, ".docx": _read_docx, ".html": _read_html, ".htm": _read_html}


def read_document(path, source_id, *, repo_root="."):
    ext = os.path.splitext(path)[1].lower()
    reader = _READERS.get(ext)
    if reader is None:
        raise DocumentReadError(f"unsupported document format: {path}")
    try:
        title, blocks = reader(path)
    except DocumentReadError:
        raise
    except Exception as exc:
        raise DocumentReadError(f"cannot read {path}: {exc}") from exc
    if not blocks:
        detail = "no text layer" if ext == ".pdf" else "no text"
        raise DocumentReadError(f"{path}: {detail}")

    title = collapse(title or "")
    if not title:
        title = os.path.splitext(os.path.basename(path))[0]

    records = _load_conv_records(repo_root)
    participant_id = "document:" + source_id
    participant = records.Participant(
        participant_id=participant_id,
        display_name=PARTICIPANT_NAME,
        email=None,
        handle=None,
    )
    messages = [
        records.Message(
            message_id=f"{source_id}#{k}",
            conversation_id=source_id,
            sender=participant_id,
            sent_at=None,
            start_seconds=None,
            end_seconds=None,
            reply_to=None,
            text=text,
            location=location,
        )
        for k, (location, text) in enumerate(blocks, 1)
    ]
    return records.Conversation(
        conversation_id=source_id,
        source_id=source_id,
        medium="document",
        title=title,
        started_at=None,
        participants=[participant],
        messages=messages,
    )
