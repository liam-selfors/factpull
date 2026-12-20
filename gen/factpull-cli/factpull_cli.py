"""The ``factpull`` command: routes each verb to its task component."""

import importlib.util
import os
import sys
from pathlib import Path

VERSION = "0.1.0a1"

_USAGE = "usage: factpull <verb> [args]"

_VERBS = [
    ("init", "scan-task", "Create factpull.toml and a sources folder"),
    ("scan", "scan-task", "List sources and what changed since the last build"),
    ("build", "build-task", "Read sources, build the model, deploy and load it"),
    ("query", "query-task", "Run a SQL query against the built database"),
    ("discrepancies", "discrepancy-task", "List open discrepancies with their evidence"),
    ("resolve", "discrepancy-task", "Record a decision about a discrepancy"),
]


def verbs():
    """Return the ``(verb, component slug, description)`` rows in order."""
    return list(_VERBS)


def _default_tool_root():
    here = Path(os.path.abspath(__file__))
    return str(next(p for p in here.parents if p.name == "gen").parent)


def _load(path, module):
    name = "factpull_cli__" + module
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


def main(argv, *, tool_root=None):
    if not argv or argv[0] in ("help", "--help", "-h"):
        print(_USAGE)
        for verb, _slug, description in _VERBS:
            print(f"  {verb:<8} {description}")
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print(f"factpull {VERSION}")
        return 0
    slugs = {verb: slug for verb, slug, _description in _VERBS}
    if first not in slugs:
        print(f"factpull: unknown verb {first}", file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3
    slug = slugs[first]
    module = slug.replace("-", "_")
    if tool_root is None:
        tool_root = _default_tool_root()
    path = os.path.join(tool_root, "gen", slug, module + ".py")
    if not os.path.isfile(path):
        print(
            f"factpull: cannot load {slug}: no module {module} in {tool_root}/gen/{slug}",
            file=sys.stderr,
        )
        return 3
    try:
        loaded = _load(path, module)
    except Exception as exc:
        print(f"factpull: cannot load {slug}: {exc}", file=sys.stderr)
        return 3
    return int(loaded.main(argv, repo_root=tool_root) or 0)
