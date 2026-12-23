"""The `factpull` command: routes each verb to its task component."""

import importlib.metadata
import importlib.util
import os
import sys
import tomllib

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


def _gen_parent():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def verbs():
    return list(_VERBS)


def version():
    root = _gen_parent()
    if root is None:
        return "0+unknown"
    path = os.path.join(root, "pyproject.toml")
    if os.path.exists(path):
        try:
            with open(path, "rb") as handle:
                data = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
            data = None
        if data is not None:
            project = data.get("project", {})
            if project.get("name") == "factpull":
                return project.get("version")
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def _print_usage(stream):
    print(_USAGE, file=stream)
    for verb, _slug, description in _VERBS:
        print(f"  {verb:<8} {description}", file=stream)


def _load(slug, tool_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(tool_root, "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    if not os.path.isfile(path):
        raise _LoadError(f"no module {module_name} in {directory}")
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    except Exception as exc:
        raise _LoadError(str(exc)) from exc
    return module


class _LoadError(Exception):
    pass


def main(argv, *, tool_root=None):
    if tool_root is None:
        tool_root = _gen_parent()
    if not argv or argv[0] in ("help", "--help", "-h"):
        _print_usage(sys.stdout)
        return 0
    first = argv[0]
    if first in ("--version", "-V"):
        print(f"factpull {version()}")
        return 0
    routes = {verb: slug for verb, slug, _description in _VERBS}
    if first not in routes:
        print(f"factpull: unknown verb {first}", file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3
    slug = routes[first]
    try:
        module = _load(slug, tool_root)
    except _LoadError as exc:
        print(f"factpull: cannot load {slug}: {exc}", file=sys.stderr)
        return 3
    return int(module.main(argv, repo_root=tool_root) or 0)
