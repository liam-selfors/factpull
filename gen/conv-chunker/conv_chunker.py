"""Conversation chunker: renders conversations as text and cuts it into chunks."""

import importlib.util
import os
import sys

_DEP_DIR = os.path.join("gen", "fp-records")
_DEP_MODULE = "fp_records"
_DEP_FILE = "fp_records.py"


def _get(obj, name):
    """Read a value from a dependency result that may be a dict or an object."""
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load_fp_records(repo_root):
    dep_dir = os.path.join(repo_root, _DEP_DIR)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), _DEP_DIR)
    path = os.path.join(dep_dir, _DEP_FILE)
    existing = sys.modules.get(_DEP_MODULE)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def render(conversations):
    parts = []
    spans = []
    pos = 0
    for i, conv in enumerate(conversations):
        if i > 0:
            parts.append("\n")
            pos += 1
        header = "== %s (%s)\n" % (conv.title or conv.conversation_id, conv.medium)
        parts.append(header)
        pos += len(header)
        names = {p.participant_id: p.display_name for p in conv.participants}
        for msg in conv.messages:
            name = names.get(msg.sender, msg.sender)
            sent_at = msg.sent_at
            when = "" if sent_at is None else " " + sent_at
            line = "[%s] %s%s: %s\n" % (
                msg.location,
                name,
                when,
                msg.text.replace("\n", " "),
            )
            parts.append(line)
            end = pos + len(line)
            spans.append((msg.message_id, pos, end))
            pos = end
    return "".join(parts), spans


def chunk_conversations(conversations, *, max_chars=6000, repo_root="."):
    source_ids = {conv.source_id for conv in conversations}
    if len(source_ids) > 1:
        raise ValueError("conversations have different source ids")
    source_id = next(iter(source_ids), None)
    module = _load_fp_records(repo_root)
    chunk_cls = _get(module, "Chunk")
    text, _spans = render(conversations)
    chunks = []

    def emit(start, end):
        chunks.append(
            chunk_cls(
                source_id=source_id,
                index=len(chunks),
                start=start,
                end=end,
                text=text[start:end],
                page=None,
            )
        )

    start = 0
    end = 0
    total = len(text)
    while end < total:
        line_end = text.index("\n", end) + 1
        if end > start and line_end - start > max_chars:
            emit(start, end)
            start = end
        end = line_end
    if end > start:
        emit(start, end)
    return text, chunks


def message_at(spans, offset):
    for message_id, start, end in spans:
        if start <= offset < end:
            return message_id
    return None
