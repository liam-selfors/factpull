"""Source discovery: lists file sources and compares them with the previous run."""

import fnmatch
import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass

_DEP_SLUG = "fp-records"
_DEP_MODULE = "fp_records"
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
    ".mbox": ("text", "application/mbox"),
    ".vtt": ("text", "text/vtt"),
    ".srt": ("text", "application/x-subrip"),
    ".zip": ("tree", "application/zip"),
    ".wav": ("audio", "audio/wav"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
    ".flac": ("audio", "audio/flac"),
    ".ogg": ("audio", "audio/ogg"),
    ".opus": ("audio", "audio/ogg"),
    ".webm": ("audio", "audio/webm"),
}


class DiscoveryError(Exception):
    pass


@dataclass(eq=True)
class ScanResult:
    new: list
    changed: list
    unchanged: list
    removed: list


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) not in ("gen", ""):
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_path = os.path.join(dep_dir, _DEP_MODULE + ".py")
    module = sys.modules.get(_DEP_MODULE)
    loaded_file = getattr(module, "__file__", None)
    if loaded_file and os.path.realpath(loaded_file) == os.path.realpath(dep_path):
        return module
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


Source = _load_records(".").Source


def detect_kind(path):
    ext = os.path.splitext(os.path.basename(path))[1].lower()
    return _KINDS.get(ext)


def _hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(_BLOCK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _files_under(path):
    if not os.path.isdir(path):
        yield path
        return
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            yield os.path.join(dirpath, name)


def discover(paths, exclude, workspace, *, repo_root="."):
    source_cls = _load_records(repo_root).Source
    workspace_prefix = os.path.join(os.path.abspath(workspace), "")
    found = {}
    for entry in paths:
        if not os.path.exists(entry):
            raise DiscoveryError("source path does not exist: " + entry)
        for file_path in _files_under(entry):
            if os.path.basename(file_path).startswith("."):
                continue
            detected = detect_kind(file_path)
            if detected is None:
                continue
            if not os.path.isfile(file_path):
                continue
            abs_path = os.path.abspath(file_path)
            if abs_path.startswith(workspace_prefix):
                source_id = abs_path[len(workspace_prefix):]
            else:
                source_id = abs_path
            source_id = source_id.replace(os.sep, "/")
            if source_id in found:
                continue
            if any(fnmatch.fnmatchcase(source_id, pattern) for pattern in exclude):
                continue
            found[source_id] = source_cls(
                source_id=source_id,
                kind=detected[0],
                path=abs_path,
                content_hash=_hash_file(abs_path),
                media_type=detected[1],
                meta={},
            )
    return [found[source_id] for source_id in sorted(found)]


def compare(sources, state_path):
    state = {}
    if os.path.exists(state_path):
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
    result = ScanResult(new=[], changed=[], unchanged=[], removed=[])
    seen = set()
    for source in sources:
        source_id = _get(source, "source_id")
        seen.add(source_id)
        if source_id not in state:
            result.new.append(source_id)
        elif state[source_id] != _get(source, "content_hash"):
            result.changed.append(source_id)
        else:
            result.unchanged.append(source_id)
    result.new.sort()
    result.changed.sort()
    result.unchanged.sort()
    result.removed = sorted(source_id for source_id in state if source_id not in seen)
    return result


def save_state(sources, state_path):
    state = {
        _get(source, "source_id"): _get(source, "content_hash") for source in sources
    }
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    with open(state_path, "wb") as f:
        f.write(text.encode("utf-8"))
