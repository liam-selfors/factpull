"""The `export` verb: have dmt export an ERD or dbt YAML from the built project."""

import importlib.util
import os
import sys

DMT_ENV = "FACTPULL_DMT"
EXTENSIONS = {"mermaid": "mmd", "dbml": "dbml", "plantuml": "puml", "dot": "dot", "svg": "svg"}

USAGE = (
    "factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg] "
    "[--out FILE] [--workspace DIR] | factpull export dbt [--out DIR] [--contracts] "
    "[--workspace DIR]\n"
)

_VALUE_OPTIONS = {
    "erd": {"--format", "--out", "--workspace"},
    "dbt": {"--out", "--workspace"},
}
_FLAG_OPTIONS = {
    "erd": set(),
    "dbt": {"--contracts"},
}


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return path
        path = parent


def _load_dependency(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    file_path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
        return existing
    spec = importlib.util.spec_from_file_location(name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _parse(argv):
    if len(argv) < 2 or argv[0] != "export" or argv[1] not in _VALUE_OPTIONS:
        return None
    what = argv[1]
    values = _VALUE_OPTIONS[what]
    flags = _FLAG_OPTIONS[what]
    opts = {}
    i = 2
    while i < len(argv):
        arg = argv[i]
        if arg in opts:
            return None
        if arg in values:
            if i + 1 >= len(argv):
                return None
            opts[arg] = argv[i + 1]
            i += 2
        elif arg in flags:
            opts[arg] = True
            i += 1
        else:
            return None
    if opts.get("--format", "mermaid") not in EXTENSIONS:
        return None
    return what, opts


def main(argv, *, repo_root="."):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(USAGE)
        return 3
    what, opts = parsed
    fmt = opts.get("--format", "mermaid")

    fp_config = _load_dependency("fp-config", repo_root)
    dmt_runner = _load_dependency("dmt-runner", repo_root)

    try:
        workspace = fp_config.find_workspace(opts.get("--workspace") or os.getcwd())
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        sys.stderr.write("factpull: %s\n" % exc)
        return 3

    project_dir = _get(_get(config, "output"), "project_dir")
    if not os.path.isfile(os.path.join(project_dir, "dmt_project.yml")):
        sys.stderr.write(
            "factpull: no model at %s; run factpull build first\n" % project_dir
        )
        return 3

    if "--out" in opts:
        path = os.path.abspath(opts["--out"])
    elif what == "erd":
        path = os.path.join(workspace, "exports", "erd." + EXTENSIONS[fmt])
    else:
        path = os.path.join(workspace, "exports", "dbt")

    if what == "erd":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        args = ["erd", "export", "--format", fmt, "--out", path]
    else:
        os.makedirs(path, exist_ok=True)
        args = ["dbt", "export", "--out", path, "--overwrite"]
        if "--contracts" in opts:
            args.append("--contracts")

    dmt_command = os.environ.get(DMT_ENV, "dmt")
    try:
        result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command)
    except dmt_runner.DmtNotFound as exc:
        sys.stderr.write("factpull: %s\n" % exc)
        return 3

    if _get(result, "ok"):
        sys.stdout.write("Wrote %s\n" % path)
        return 0

    lines = ["factpull: dmt %s export failed (exit %s)" % (what, _get(result, "exit_code"))]
    diagnostics = _get(result, "diagnostics")
    for diag in diagnostics:
        lines.append(
            "  %s:%s: %s %s: %s"
            % (
                _get(diag, "path"),
                _get(diag, "line"),
                _get(diag, "severity"),
                _get(diag, "code"),
                _get(diag, "message"),
            )
        )
    if not diagnostics:
        for line in _get(result, "stderr").splitlines():
            if line.strip():
                lines.append("  " + line)
    sys.stderr.write("\n".join(lines) + "\n")
    return 1
