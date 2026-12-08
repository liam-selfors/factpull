"""Source discovery: walk configured paths into sorted file sources and
compare them with the previous run's state."""

import fnmatch
import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field

_BLOCK_SIZE = 1024 * 1024

_KINDS = {
    ".csv": ("table", "text/csv"),
    ".tsv": ("table", "text/tab-separated-values"),
    ".xlsx": (
        "table",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    ".json": ("tree", "application/json"),
    ".jsonl": ("tree", "application/x-ndjson"),
    ".ndjson": ("tree", "application/x-ndjson"),
    ".xml": ("tree", "application/xml"),
    ".log": ("log", "text/plain"),
    ".txt": ("text", "text/plain"),
    ".md": ("text", "text/markdown"),
    ".markdown": ("text", "text/markdown"),
    ".html": ("text", "text/html"),
    ".htm": ("text", "text/html"),
    ".pdf": ("text", "application/pdf"),
    ".docx": (
        "text",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".eml": ("text", "message/rfc822"),
}


class DiscoveryError(Exception):
    pass


@dataclass(eq=True)
class ScanResult:
    new: list = field(default_factory=list)
    changed: list = field(default_factory=list)
    unchanged: list = field(default_factory=list)
    removed: list = field(default_factory=list)


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dependency(repo_root, slug, module_name):
    dep_dir = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(dep_dir):
        root = _tool_root()
        if root is not None:
            dep_dir = os.path.join(root, "gen", slug)
    file_path = os.path.realpath(os.path.join(dep_dir, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def detect_kind(path):
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    return _KINDS.get(ext)


def _hash_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(_BLOCK_SIZE)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _source_id(abs_path, workspace):
    rel = os.path.relpath(abs_path, workspace)
    if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        return abs_path.replace(os.sep, "/")
    return rel.replace(os.sep, "/")


def _iter_files(root):
    if os.path.isfile(root):
        if not os.path.basename(root).startswith("."):
            yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith("."):
                continue
            full = os.path.join(dirpath, name)
            if os.path.isfile(full):
                yield full


def discover(paths, exclude, workspace, *, repo_root="."):
    fp_records = _load_dependency(repo_root, "fp-records", "fp_records")
    workspace_abs = os.path.abspath(workspace)
    found = {}
    for p in paths:
        if not os.path.exists(p):
            raise DiscoveryError(f"source path does not exist: {p}")
        for file_path in _iter_files(os.path.abspath(p)):
            detected = detect_kind(file_path)
            if detected is None:
                continue
            sid = _source_id(file_path, workspace_abs)
            if sid in found:
                continue
            if any(fnmatch.fnmatchcase(sid, pat) for pat in exclude):
                continue
            kind, media_type = detected
            found[sid] = fp_records.Source(
                source_id=sid,
                kind=kind,
                path=file_path,
                content_hash=_hash_file(file_path),
                media_type=media_type,
                meta={},
            )
    return [found[sid] for sid in sorted(found)]


def _read_state(state_path):
    if not os.path.exists(state_path):
        return {}
    with open(state_path, encoding="utf-8") as f:
        return json.load(f)


def compare(sources, state_path):
    state = _read_state(state_path)
    result = ScanResult()
    seen = set()
    for src in sources:
        sid = _get(src, "source_id")
        seen.add(sid)
        if sid not in state:
            result.new.append(sid)
        elif state[sid] != _get(src, "content_hash"):
            result.changed.append(sid)
        else:
            result.unchanged.append(sid)
    result.removed = [sid for sid in state if sid not in seen]
    result.new.sort()
    result.changed.sort()
    result.unchanged.sort()
    result.removed.sort()
    return result


def save_state(sources, state_path):
    data = {_get(s, "source_id"): _get(s, "content_hash") for s in sources}
    parent = os.path.dirname(state_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
