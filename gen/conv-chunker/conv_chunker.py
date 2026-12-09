"""Conversation chunker: renders conversations as text and cuts it into chunks at message boundaries."""

import importlib.util
import os
import sys


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_fp_records(repo_root):
    d = os.path.join(repo_root, "gen", "fp-records")
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", "fp-records")
    path = os.path.realpath(os.path.join(d, "fp_records.py"))
    existing = sys.modules.get("fp_records")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location("fp_records", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fp_records"] = mod
    spec.loader.exec_module(mod)
    return mod


def render(conversations):
    parts = []
    spans = []
    pos = 0
    for i, conv in enumerate(conversations):
        if i > 0:
            parts.append("\n")
            pos += 1
        title = conv.title
        if not title:
            title = conv.conversation_id
        header = "== " + str(title) + " (" + str(conv.medium) + ")\n"
        parts.append(header)
        pos += len(header)
        names = {}
        for p in conv.participants:
            names.setdefault(p.participant_id, p.display_name)
        for msg in conv.messages:
            sender = msg.sender
            name = names.get(sender, sender)
            sent_at = msg.sent_at
            when = "" if sent_at is None else " " + str(sent_at)
            body = str(msg.text).replace("\n", " ")
            line = "[" + str(msg.location) + "] " + str(name) + when + ": " + body + "\n"
            parts.append(line)
            end = pos + len(line)
            spans.append((msg.message_id, pos, end))
            pos = end
    return "".join(parts), spans


def chunk_conversations(conversations, *, max_chars=6000, repo_root="."):
    if not conversations:
        return "", []
    source_id = conversations[0].source_id
    for conv in conversations:
        if conv.source_id != source_id:
            raise ValueError("conversations have different source_id values")
    fp = _load_fp_records(repo_root)
    text, _spans = render(conversations)
    chunks = []
    n = len(text)
    chunk_start = 0
    chunk_end = 0
    pos = 0
    while pos < n:
        nl = text.find("\n", pos)
        line_end = nl + 1
        if chunk_end > chunk_start and line_end - chunk_start > max_chars:
            chunks.append(fp.Chunk(source_id=source_id, index=len(chunks), start=chunk_start,
                                   end=chunk_end, text=text[chunk_start:chunk_end], page=None))
            chunk_start = chunk_end
        chunk_end = line_end
        pos = line_end
    chunks.append(fp.Chunk(source_id=source_id, index=len(chunks), start=chunk_start,
                           end=chunk_end, text=text[chunk_start:chunk_end], page=None))
    return text, chunks


def message_at(spans, offset):
    for message_id, start, end in spans:
        if start <= offset < end:
            return message_id
    return None
