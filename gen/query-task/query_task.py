"""The `factpull query` verb: run one SQL statement against the build's DuckDB file."""

import datetime
import decimal
import importlib.util
import os
import re
import sys

import duckdb

_USAGE = "factpull: usage: factpull query SQL [--workspace DIR] [--no-header]\n"


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return current
        current = parent


def _load_dependency(slug, repo_root):
    module_name = slug.replace("-", "_")
    dep_dir = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(dep_dir, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _one_line(message):
    def repl(match):
        text = match.group(0)
        if "\n" in text or "\r" in text:
            return " "
        return text

    return re.sub(r"\s+", repl, message).strip()


def format_value(value):
    if value is None:
        text = ""
    elif value is True:
        text = "true"
    elif value is False:
        text = "false"
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    elif isinstance(value, decimal.Decimal):
        text = str(value)
    elif isinstance(value, (datetime.date, datetime.datetime)):
        text = value.isoformat()
    else:
        text = str(value)
    return text.replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _parse(argv):
    rest = list(argv[1:])
    if not rest or rest[0].startswith("-"):
        return None
    sql = rest[0]
    workspace = None
    header = True
    i = 1
    while i < len(rest):
        arg = rest[i]
        if arg == "--workspace":
            if i + 1 >= len(rest):
                return None
            workspace = rest[i + 1]
            i += 2
        elif arg == "--no-header":
            header = False
            i += 1
        else:
            return None
    return sql, workspace, header


def main(argv, *, repo_root=os.getcwd()):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(_USAGE)
        return 3
    sql, workspace_dir, header = parsed

    fp_config = _load_dependency("fp-config", repo_root)
    try:
        workspace = fp_config.find_workspace(
            workspace_dir if workspace_dir is not None else os.getcwd()
        )
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        sys.stderr.write("factpull: " + _one_line(str(exc)) + "\n")
        return 3

    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        sys.stderr.write("factpull: query supports only the duckdb target\n")
        return 3
    path = _get(output, "duckdb_path")
    if not os.path.exists(path):
        sys.stderr.write(
            "factpull: no database at " + path + "; run factpull build first\n"
        )
        return 1

    try:
        con = duckdb.connect(path, read_only=True)
        try:
            cursor = con.execute(sql)
            columns = [d[0] for d in cursor.description]
            rows = cursor.fetchall()
        finally:
            con.close()
    except duckdb.Error as exc:
        sys.stderr.write("factpull: " + _one_line(str(exc)) + "\n")
        return 1

    lines = []
    if header:
        lines.append("\t".join(columns) + "\n")
    for row in rows:
        lines.append("\t".join(format_value(v) for v in row) + "\n")
    sys.stdout.write("".join(lines))
    return 0
