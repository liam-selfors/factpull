"""Source discovery: find file sources, hash them and compare with the last run."""

import dataclasses
import fnmatch
import hashlib
import importlib.util
import json
import os
import sys

_DEP_SLUG = "fp-records"
_DEP_MODULE = "fp_records"
_BLOCK = 1024 * 1024

_KINDS = {
    ".csv": ("table", "text/csv"),
    ".tsv": ("table", "text/tab-separated-values"),
    ".xlsx": ("table", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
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
    ".docx": ("text", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".eml": ("text", "message/rfc822"),
}


class DiscoveryError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class ScanResult:
    new: list = dataclasses.field(default_factory=list)
    changed: list = dataclasses.field(default_factory=list)
    unchanged: list = dataclasses.field(default_factory=list)
    removed: list = dataclasses.field(default_factory=list)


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
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    file_path = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


Source = _get(_load_dep(os.getcwd()), "Source")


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
    if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        return abs_path.replace(os.sep, "/")
    return rel.replace(os.sep, "/")


def discover(paths, exclude, workspace, *, repo_root="."):
    source_cls = _get(_load_dep(repo_root), "Source")
    workspace_abs = os.path.abspath(workspace)
    files = []
    for p in paths:
        if not os.path.exists(p):
            raise DiscoveryError(f"source path does not exist: {p}")
        if os.path.isdir(p):
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for name in filenames:
                    files.append(os.path.join(dirpath, name))
        else:
            files.append(p)

    found = {}
    for f in files:
        name = os.path.basename(f)
        if name.startswith(".") or not os.path.isfile(f):
            continue
        detected = detect_kind(name)
        if detected is None:
            continue
        abs_path = os.path.abspath(f)
        sid = _source_id(abs_path, workspace_abs)
        if sid in found or any(fnmatch.fnmatchcase(sid, pat) for pat in exclude):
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


def _read_state(state_path):
    if not os.path.exists(state_path):
        return {}
    with open(state_path, "r", encoding="utf-8") as f:
        return json.load(f)


def compare(sources, state_path):
    state = _read_state(state_path)
    result = ScanResult()
    seen = set()
    for s in sources:
        sid = _get(s, "source_id")
        seen.add(sid)
        if sid not in state:
            result.new.append(sid)
        elif state[sid] != _get(s, "content_hash"):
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
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    with open(state_path, "wb") as f:
        f.write(text.encode("utf-8"))
