"""Conversation Chunker: renders conversations as text and cuts it into chunks."""

import hashlib
import importlib.util
import os
import re
import sys

LAYOUTS = (1, 2)

_COUNTED = re.compile(r"(?:^| )(?:message|paragraph|table|row) [0-9]+\Z")


def label(location):
    if location is None:
        return ""
    parts = []
    for part in location.split(", "):
        part = _COUNTED.sub("", part).strip()
        if part:
            parts.append(part)
    return ", ".join(parts)


def _lines(conversations, layout):
    """Return a list of (line, message_id or None, is_header)."""
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout: {layout!r}")
    lines = []
    for i, conv in enumerate(conversations):
        if i > 0:
            lines.append(("\n", None, False))
        title = conv.title or conv.conversation_id
        lines.append((f"== {title} ({conv.medium})\n", None, True))
        names = {p.participant_id: p.display_name for p in conv.participants}
        for msg in conv.messages:
            if layout == 1:
                prefix = f"[{msg.location}] "
            else:
                loc = label(msg.location)
                prefix = f"[{loc}] " if loc else ""
            name = names.get(msg.sender, msg.sender)
            when = "" if msg.sent_at is None else f" {msg.sent_at}"
            text = msg.text.replace("\n", " ")
            lines.append((f"{prefix}{name}{when}: {text}\n", msg.message_id, False))
    return lines


def render(conversations, *, layout=2):
    lines = _lines(conversations, layout)
    spans = []
    pos = 0
    for line, mid, _ in lines:
        end = pos + len(line)
        if mid is not None:
            spans.append((mid, pos, end))
        pos = end
    return "".join(line for line, _, _ in lines), spans


def message_at(spans, offset):
    for mid, start, end in spans:
        if start <= offset < end:
            return mid
    return None


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _pack(lines, max_chars):
    """Greedy packing; returns list of line-count groups."""
    groups = []
    cur = []
    size = 0
    for line in lines:
        if cur and size + len(line) > max_chars:
            groups.append(cur)
            cur = []
            size = 0
        cur.append(line)
        size += len(line)
    if cur:
        groups.append(cur)
    return groups


def chunk_conversations(conversations, *, max_chars=6000, layout=2, repo_root="."):
    source_ids = {conv.source_id for conv in conversations}
    if len(source_ids) > 1:
        raise ValueError("conversations have different source ids")
    lines = _lines(conversations, layout)
    text = "".join(line for line, _, _ in lines)
    fp_records = _load("fp-records", repo_root)

    if layout == 1:
        segments = [[line for line, _, _ in lines]]
    else:
        seg_size = max_chars * 5 // 3
        segments = []
        cur = []
        for i, (line, _, is_header) in enumerate(lines):
            if is_header and i > 0 and cur:
                segments.append(cur)
                cur = []
            cur.append(line)
            h = int(hashlib.sha256(line.encode("utf-8")).hexdigest()[:8], 16)
            if h * seg_size < len(line) * 2**32:
                segments.append(cur)
                cur = []
        if cur:
            segments.append(cur)

    chunks = []
    pos = 0
    source_id = conversations[0].source_id if conversations else None
    for segment in segments:
        for group in _pack(segment, max_chars):
            body = "".join(group)
            end = pos + len(body)
            chunks.append(fp_records.Chunk(
                source_id=source_id, index=len(chunks), start=pos, end=end,
                text=body, page=None,
            ))
            pos = end
    return text, chunks
