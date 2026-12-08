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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _one_line(error):
    text = re.sub(
        r"\s+",
        lambda m: " " if ("\n" in m.group(0) or "\r" in m.group(0)) else m.group(0),
        str(error),
    )
    return text.strip()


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
    elif isinstance(value, datetime.date):
        text = value.isoformat()
    else:
        text = str(value)
    return text.replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _parse(argv):
    args = list(argv[1:])
    if not args or args[0].startswith("-"):
        return None
    sql = args[0]
    workspace = None
    header = True
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--workspace":
            if i + 1 >= len(args):
                return None
            workspace = args[i + 1]
            i += 2
        elif arg == "--no-header":
            header = False
            i += 1
        else:
            return None
    return sql, workspace, header


def main(argv, *, repo_root="."):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(_USAGE)
        return 3
    sql, workspace_dir, header = parsed

    fp_config = _load("fp-config", repo_root)
    config_error = getattr(fp_config, "ConfigError")
    try:
        workspace = fp_config.find_workspace(
            workspace_dir if workspace_dir is not None else os.getcwd()
        )
        config = fp_config.load_config(workspace)
    except config_error as exc:
        sys.stderr.write("factpull: " + _one_line(exc) + "\n")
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
            con.execute(sql)
            columns = [d[0] for d in con.description]
            rows = con.fetchall()
        finally:
            con.close()
    except duckdb.Error as exc:
        sys.stderr.write("factpull: " + _one_line(exc) + "\n")
        return 1

    lines = []
    if header:
        lines.append("\t".join(columns) + "\n")
    for row in rows:
        lines.append("\t".join(format_value(v) for v in row) + "\n")
    sys.stdout.write("".join(lines))
    return 0
