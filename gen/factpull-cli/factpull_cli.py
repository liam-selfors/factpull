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
]

_USAGE = "usage: factpull <verb> [args]"


def verbs():
    return list(_VERBS)


def _default_tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(slug, tool_root):
    module_name = slug.replace("-", "_")
    path = os.path.join(tool_root, "gen", slug, module_name + ".py")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no module {module_name} in {tool_root}/gen/{slug}")
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def main(argv, *, tool_root=None):
    argv = list(argv)
    if not argv or argv[0] in ("help", "--help", "-h"):
        print(_USAGE)
        for verb, _slug, description in _VERBS:
            print(f"  {verb:<8} {description}")
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print(f"factpull {VERSION}")
        return 0
    routes = {verb: slug for verb, slug, _description in _VERBS}
    if first not in routes:
        print(f"factpull: unknown verb {first}", file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3
    if tool_root is None:
        tool_root = _default_tool_root()
    slug = routes[first]
    try:
        module = _load(slug, tool_root)
    except Exception as exc:
        print(f"factpull: cannot load {slug}: {exc}", file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
