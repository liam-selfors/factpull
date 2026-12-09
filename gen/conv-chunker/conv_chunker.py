"""Conversation Chunker: render conversations as text and cut it into chunks."""

import importlib.util
import os
import sys

_DEP_SLUG = "fp-records"
_DEP_MODULE = "fp_records"


def _tool_root():
    path = os.path.dirname(os.path.realpath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return path
        path = parent


def _load_fp_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_file = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == dep_file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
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
        title = conv.title
        if not title:
            title = conv.conversation_id
        header = f"== {title} ({conv.medium})\n"
        parts.append(header)
        pos += len(header)
        names = {}
        for participant in conv.participants:
            names.setdefault(participant.participant_id, participant.display_name)
        for msg in conv.messages:
            name = names.get(msg.sender, msg.sender)
            when = "" if msg.sent_at is None else f" {msg.sent_at}"
            text = msg.text.replace("\n", " ")
            line = f"[{msg.location}] {name}{when}: {text}\n"
            parts.append(line)
            spans.append((msg.message_id, pos, pos + len(line)))
            pos += len(line)
    return "".join(parts), spans


def chunk_conversations(conversations, *, max_chars=6000, repo_root="."):
    if not conversations:
        return "", []
    source_ids = {conv.source_id for conv in conversations}
    if len(source_ids) != 1:
        raise ValueError("conversations have different source ids: "
                         + ", ".join(sorted(map(str, source_ids))))
    source_id = conversations[0].source_id
    fp_records = _load_fp_records(repo_root)
    Chunk = fp_records.Chunk
    text, _spans = render(conversations)
    chunks = []
    start = 0
    end = 0
    for line in text.splitlines(keepends=True):
        if end > start and end + len(line) - start > max_chars:
            chunks.append(Chunk(source_id=source_id, index=len(chunks),
                                start=start, end=end, text=text[start:end],
                                page=None))
            start = end
        end += len(line)
    if end > start:
        chunks.append(Chunk(source_id=source_id, index=len(chunks),
                            start=start, end=end, text=text[start:end],
                            page=None))
    return text, chunks


def message_at(spans, offset):
    for message_id, start, end in spans:
        if start <= offset < end:
            return message_id
    return None
