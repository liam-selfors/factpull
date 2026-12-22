"""The `export` verb: have dmt export an ERD or dbt YAML from the built project."""

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile

DMT_ENV = "FACTPULL_DMT"
EXTENSIONS = {"mermaid": "mmd", "dbml": "dbml", "plantuml": "puml", "dot": "dot", "svg": "svg"}

USAGE = (
    "factpull: usage: factpull export erd [--format mermaid|dbml|plantuml|dot|svg] "
    "[--out FILE] [--workspace DIR] | factpull export dbt [--out DIR] [--contracts] "
    "[--workspace DIR]\n"
)

MANIFEST_NAME = ".factpull-dbt.json"

_VALUE_OPTIONS = {
    "erd": ("--format", "--out", "--workspace"),
    "dbt": ("--out", "--workspace"),
}
_FLAG_OPTIONS = {
    "erd": (),
    "dbt": ("--contracts",),
}


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _parse(argv):
    if len(argv) < 2 or argv[1] not in _VALUE_OPTIONS:
        return None
    what = argv[1]
    values = {}
    flags = set()
    rest = argv[2:]
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in _VALUE_OPTIONS[what]:
            if arg in values or i + 1 >= len(rest):
                return None
            values[arg] = rest[i + 1]
            i += 2
        elif arg in _FLAG_OPTIONS[what]:
            if arg in flags:
                return None
            flags.add(arg)
            i += 1
        else:
            return None
    fmt = values.get("--format", "mermaid")
    if fmt not in EXTENSIONS:
        return None
    return what, values, flags, fmt


def _sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _valid_rel(path):
    if os.path.isabs(path) or path.startswith("/") or "\\" in path:
        return False
    for part in path.split("/"):
        if part in ("", ".", ".."):
            return False
    return True


def _files_under(root):
    found = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for filename in filenames:
            full = os.path.join(dirpath, filename)
            found.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return found


def _read_manifest(out, is_default):
    manifest_path = os.path.join(out, MANIFEST_NAME)
    if not os.path.exists(manifest_path):
        if is_default:
            return {rel: _sha256_file(os.path.join(out, rel)) for rel in _files_under(out)}
        return {}
    try:
        with open(manifest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return {}
    return {rel: sha for rel, sha in data["files"].items() if _valid_rel(rel)}


def _is_factpulls(out, rel, manifest):
    full = os.path.join(out, *rel.split("/"))
    return rel in manifest and os.path.isfile(full) and _sha256_file(full) == manifest[rel]


def _place_dbt(tmp, out, is_default):
    manifest = _read_manifest(out, is_default)
    new_files = sorted(_files_under(tmp))

    conflicts = sorted(
        rel for rel in new_files
        if os.path.exists(os.path.join(out, *rel.split("/")))
        and not _is_factpulls(out, rel, manifest)
    )
    if conflicts:
        sys.stderr.write(
            "factpull: not replacing files in %s that Factpull did not write or that "
            "changed since: %s\n" % (out, ", ".join(conflicts))
        )
        return 3

    stale = {}
    for rel in manifest:
        if rel not in new_files:
            stale[rel] = _is_factpulls(out, rel, manifest)

    written = {}
    for rel in new_files:
        with open(os.path.join(tmp, *rel.split("/")), "rb") as fh:
            data = fh.read()
        dest = os.path.join(out, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)
        written[rel] = hashlib.sha256(data).hexdigest()

    kept = []
    removed = []
    for rel, ours in stale.items():
        full = os.path.join(out, *rel.split("/"))
        if ours:
            os.remove(full)
            removed.append(rel)
            d = os.path.dirname(full)
            while d != out and not os.listdir(d):
                os.rmdir(d)
                d = os.path.dirname(d)
        elif os.path.exists(full):
            kept.append(rel)

    with open(os.path.join(out, MANIFEST_NAME), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"files": written}, indent=2, sort_keys=True) + "\n")

    sys.stdout.write("Wrote %s\n" % out)
    for rel in sorted(kept):
        sys.stdout.write("Kept %s: changed since Factpull wrote it\n" % rel)
    if removed:
        sys.stdout.write(
            "Removed %d file(s) no longer exported: %s\n" % (len(removed), ", ".join(sorted(removed)))
        )
    return 0


def main(argv, *, repo_root="."):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(USAGE)
        return 3
    what, values, flags, fmt = parsed

    fp_config = _load("fp-config", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)

    try:
        workspace = fp_config.find_workspace(values.get("--workspace", os.getcwd()))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        sys.stderr.write("factpull: %s\n" % exc)
        return 3

    project_dir = _get(_get(config, "output"), "project_dir")
    if not os.path.isfile(os.path.join(project_dir, "dmt_project.yml")):
        sys.stderr.write("factpull: no model at %s; run factpull build first\n" % project_dir)
        return 3

    is_default = "--out" not in values
    if not is_default:
        out = os.path.abspath(values["--out"])
    elif what == "erd":
        out = os.path.join(workspace, "exports", "erd." + EXTENSIONS[fmt])
    else:
        out = os.path.join(workspace, "exports", "dbt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if what == "dbt":
        os.makedirs(out, exist_ok=True)

    dmt_command = os.environ.get(DMT_ENV, "dmt")

    if what == "erd":
        args = ["erd", "export", "--format", fmt, "--out", out]
        try:
            result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command)
        except dmt_runner.DmtNotFound as exc:
            sys.stderr.write("factpull: %s\n" % exc)
            return 3
        if not _get(result, "ok"):
            return _report_failure(what, result)
        sys.stdout.write("Wrote %s\n" % out)
        return 0

    tmp = tempfile.mkdtemp()
    try:
        args = ["dbt", "export", "--out", tmp]
        if "--contracts" in flags:
            args.append("--contracts")
        try:
            result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command)
        except dmt_runner.DmtNotFound as exc:
            sys.stderr.write("factpull: %s\n" % exc)
            return 3
        if not _get(result, "ok"):
            return _report_failure(what, result)
        return _place_dbt(tmp, out, is_default)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _report_failure(what, result):
    sys.stderr.write("factpull: dmt %s export failed (exit %s)\n" % (what, _get(result, "exit_code")))
    diagnostics = _get(result, "diagnostics")
    for diag in diagnostics:
        sys.stderr.write(
            "  %s:%s: %s %s: %s\n" % (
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
                sys.stderr.write("  %s\n" % line)
    return 1
