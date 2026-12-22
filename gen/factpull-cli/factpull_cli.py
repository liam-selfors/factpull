"""The `factpull` command: routes each verb to its task component."""

import importlib.util
import os
import sys
from pathlib import Path

VERSION = "0.1.0a3"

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


def verbs() -> list[tuple[str, str, str]]:
    return list(_VERBS)


def _default_tool_root() -> str:
    here = Path(__file__).resolve()
    gen_dir = next(p for p in here.parents if p.name == "gen")
    return str(gen_dir.parent)


def _print_usage(stream) -> None:
    print(_USAGE, file=stream)
    for verb, _slug, description in _VERBS:
        print(f"  {verb:<8} {description}", file=stream)


def _load(slug: str, tool_root: str):
    module_name = slug.replace("-", "_")
    module_dir = f"{tool_root}/gen/{slug}"
    module_path = os.path.join(module_dir, f"{module_name}.py")
    if not os.path.isfile(module_path):
        raise ImportError(f"no module {module_name} in {module_dir}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def main(argv: list[str], *, tool_root: str | None = None) -> int:
    if tool_root is None:
        tool_root = _default_tool_root()

    first = argv[0] if argv else None

    if first in ("--version", "-V"):
        print(f"factpull {VERSION}")
        return 0

    if first is None or first in ("help", "--help", "-h"):
        _print_usage(sys.stdout)
        return 0

    slug = None
    for verb, verb_slug, _description in _VERBS:
        if verb == first:
            slug = verb_slug
            break

    if slug is None:
        print(f"factpull: unknown verb {first}", file=sys.stderr)
        print(_USAGE, file=sys.stderr)
        return 3

    try:
        module = _load(slug, tool_root)
    except Exception as exc:
        print(f"factpull: cannot load {slug}: {exc}", file=sys.stderr)
        return 3

    return int(module.main(argv, repo_root=tool_root) or 0)
