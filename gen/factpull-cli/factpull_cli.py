"""The `factpull` command: routes each verb to its task component."""

import importlib.metadata
import importlib.util
import os
import sys
import tomllib

_USAGE = "usage: factpull <verb> [args]"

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


def verbs():
    return list(_VERBS)


def _gen_root():
    """Parent of the nearest directory named `gen` above this file, or None."""
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def version():
    root = _gen_root()
    if root is None:
        return "0+unknown"
    path = os.path.join(root, "pyproject.toml")
    if os.path.exists(path):
        try:
            with open(path, "rb") as handle:
                data = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
        project = data.get("project", {})
        if project.get("name") == "factpull":
            return project.get("version")
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def _print_usage():
    width = max(len(verb) for verb, _, _ in _VERBS) + 2
    print(_USAGE)
    for verb, _, description in _VERBS:
        print("  " + verb.ljust(width) + description)


def _load(slug, tool_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(tool_root, "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    if not os.path.exists(path):
        raise ImportError("no module " + module_name + " in " + directory)
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _gen_root()
    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_usage()
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print("factpull " + version())
        return 0
    routes = {verb: slug for verb, slug, _ in _VERBS}
    if first not in routes:
        print("factpull: unknown verb " + first, file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3
    slug = routes[first]
    try:
        module = _load(slug, tool_root)
    except Exception as exc:
        print("factpull: cannot load " + slug + ": " + str(exc), file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
