"""The `factpull` command: routes each verb to its task component."""

import importlib.util
import os
import sys

VERSION = "0.1.0a2"

_VERBS = [
    ("init", "scan-task", "Create factpull.toml and a sources folder"),
    ("scan", "scan-task", "List sources and what changed since the last build"),
    ("build", "build-task", "Read sources, build the model, deploy and load it"),
    ("query", "query-task", "Run a SQL query against the built database"),
    ("discrepancies", "discrepancy-task", "List open discrepancies with their evidence"),
    ("resolve", "discrepancy-task", "Record a decision about a discrepancy"),
    ("report", "report-task", "Decisions this week and open action items"),
    ("review", "report-task", "List claims stated with low confidence"),
    ("history", "report-task", "Show every value an entity's claims have had"),
    ("eval", "eval-task", "Score extraction and disagreements against answer keys"),
    ("export", "export-task", "Export the model as an ERD or dbt YAML through dmt"),
]

_USAGE = "usage: factpull <verb> [args]"


def verbs():
    return list(_VERBS)


def _default_tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return parent
        path = parent


def _load(slug, tool_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(tool_root, "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    if not os.path.isfile(path):
        raise ImportError("no module %s in %s" % (module_name, directory))
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def main(argv, *, tool_root=None):
    argv = list(argv)
    if tool_root is None:
        tool_root = _default_tool_root()
    first = argv[0] if argv else None

    if first in ("--version", "-V"):
        print("factpull %s" % VERSION)
        return 0

    if first is None or first in ("help", "--help", "-h"):
        print(_USAGE)
        for verb, _slug, description in _VERBS:
            print("  %-8s %s" % (verb, description))
        return 0

    for verb, slug, _description in _VERBS:
        if verb == first:
            try:
                module = _load(slug, tool_root)
            except Exception as exc:
                print("factpull: cannot load %s: %s" % (slug, exc), file=sys.stderr)
                return 3
            return int(module.main(argv, repo_root=tool_root) or 0)

    print("factpull: unknown verb %s" % first, file=sys.stderr)
    print(_USAGE, file=sys.stderr)
    return 3
