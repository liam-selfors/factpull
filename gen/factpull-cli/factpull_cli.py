"""The `factpull` command: routes each verb to its task component."""

import importlib.util
import os
import sys
from pathlib import Path

VERSION = "0.1.0"

_VERBS = [
    ("init", "scan-task", "Create factpull.toml and a sources folder"),
    ("scan", "scan-task", "List sources and what changed since the last build"),
    ("build", "build-task", "Read sources, build the model, deploy and load it"),
    ("query", "query-task", "Run a SQL query against the built database"),
]

_USAGE = "usage: factpull <verb> [args]"


def verbs():
    return list(_VERBS)


def _default_tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return str(parent.parent)
    return None


def _load(tool_root, slug):
    module = slug.replace("-", "_")
    path = os.path.join(tool_root, "gen", slug, module + ".py")
    if not os.path.isfile(path):
        raise _LoadError(f"no module {module} in {tool_root}/gen/{slug}")
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:
        raise _LoadError(str(exc)) from exc
    return mod


class _LoadError(Exception):
    pass


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _default_tool_root()
    if argv and argv[0] in ("--version", "-V"):
        print(f"factpull {VERSION}")
        return 0
    if not argv or argv[0] in ("help", "--help", "-h"):
        print(_USAGE)
        for verb, _slug, desc in _VERBS:
            print(f"  {verb:<8} {desc}")
        return 0
    for verb, slug, _desc in _VERBS:
        if argv[0] == verb:
            try:
                mod = _load(tool_root, slug)
            except _LoadError as exc:
                print(f"factpull: cannot load {slug}: {exc}", file=sys.stderr)
                return 3
            return int(mod.main(argv, repo_root=tool_root) or 0)
    print(f"factpull: unknown verb {argv[0]}", file=sys.stderr)
    print(_USAGE, file=sys.stderr)
    return 3
