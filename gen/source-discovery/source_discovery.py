"""Source discovery: turn configured paths into sorted file sources and
compare them with the previous run's state."""

import dataclasses
import fnmatch
import hashlib
import importlib.util
import json
import os
import sys

_DEP_SLUG = "fp-records"
_DEP_MODULE = "fp_records"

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
    ".mbox": ("text", "application/mbox"),
    ".vtt": ("text", "text/vtt"),
    ".srt": ("text", "application/x-subrip"),
    ".zip": ("tree", "application/zip"),
}

_BLOCK = 1024 * 1024


class DiscoveryError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class ScanResult:
    new: list = dataclasses.field(default_factory=list)
    changed: list = dataclasses.field(default_factory=list)
    unchanged: list = dataclasses.field(default_factory=list)
    removed: list = dataclasses.field(default_factory=list)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(repo_root):
    dep_dir = os.path.join(os.path.abspath(repo_root), "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_file = os.path.join(dep_dir, _DEP_MODULE + ".py")
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(dep_file):
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _source_class(repo_root):
    return _get(_load_dep(repo_root), "Source")


Source = _source_class(os.getcwd())


def detect_kind(path):
    ext = os.path.splitext(os.path.basename(path))[1].lower()
    return _KINDS.get(ext)


def _hash_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(_BLOCK), b""):
            h.update(block)
    return h.hexdigest()


def _source_id(abs_path, workspace_abs):
    rel = os.path.relpath(abs_path, workspace_abs)
    if os.path.commonpath([abs_path, workspace_abs]) == workspace_abs:
        return rel.replace(os.sep, "/")
    return abs_path.replace(os.sep, "/")


def _iter_files(path):
    if os.path.isfile(path):
        yield path
        return
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            yield os.path.join(dirpath, name)


def discover(paths, exclude, workspace, *, repo_root="."):
    source_cls = _source_class(repo_root)
    workspace_abs = os.path.abspath(workspace)
    found = {}
    for entry in paths:
        if not os.path.exists(entry):
            raise DiscoveryError(f"source path does not exist: {entry}")
        for file_path in _iter_files(entry):
            if os.path.basename(file_path).startswith("."):
                continue
            if not os.path.isfile(file_path):
                continue
            detected = detect_kind(file_path)
            if detected is None:
                continue
            abs_path = os.path.abspath(file_path)
            sid = _source_id(abs_path, workspace_abs)
            if any(fnmatch.fnmatchcase(sid, pat) for pat in exclude):
                continue
            if sid in found:
                continue
            kind, media_type = detected
            found[sid] = source_cls(
                source_id=sid,
                kind=kind,
                path=abs_path,
                content_hash=_hash_file(abs_path),
                media_type=media_type,
                meta={},
            )
    return [found[sid] for sid in sorted(found)]


def compare(sources, state_path):
    recorded = {}
    if os.path.exists(state_path):
        with open(state_path, "r", encoding="utf-8") as f:
            recorded = json.load(f)
    result = ScanResult()
    seen = set()
    for src in sources:
        sid = _get(src, "source_id")
        seen.add(sid)
        if sid not in recorded:
            result.new.append(sid)
        elif recorded[sid] != _get(src, "content_hash"):
            result.changed.append(sid)
        else:
            result.unchanged.append(sid)
    result.removed = [sid for sid in recorded if sid not in seen]
    result.new.sort()
    result.changed.sort()
    result.unchanged.sort()
    result.removed.sort()
    return result


def save_state(sources, state_path):
    data = {_get(s, "source_id"): _get(s, "content_hash") for s in sources}
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    with open(state_path, "wb") as f:
        f.write(text.encode("utf-8"))
