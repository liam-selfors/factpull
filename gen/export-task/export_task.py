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

MANIFEST = ".factpull-dbt.json"

_OPTIONS = {
    "erd": {"--format": True, "--out": True, "--workspace": True},
    "dbt": {"--out": True, "--contracts": False, "--workspace": True},
}


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.abspath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _parse(argv):
    if len(argv) < 2 or argv[1] not in _OPTIONS:
        return None
    what = argv[1]
    allowed = _OPTIONS[what]
    rest = argv[2:]
    opts = {}
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg not in allowed or arg in opts:
            return None
        if allowed[arg]:
            if i + 1 >= len(rest):
                return None
            opts[arg] = rest[i + 1]
            i += 2
        else:
            opts[arg] = True
            i += 1
    if opts.get("--format", "mermaid") not in EXTENSIONS:
        return None
    return what, opts


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _safe(rel):
    if os.path.isabs(rel) or "\\" in rel:
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


def _read_manifest(path):
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict) or not all(isinstance(v, str) for v in files.values()):
        return {}
    return {k: v for k, v in files.items() if _safe(k)}


def _walk(directory):
    found = {}
    for root, _dirs, files in os.walk(directory):
        for name in files:
            full = os.path.join(root, name)
            found[os.path.relpath(full, directory).replace(os.sep, "/")] = full
    return found


def _report_failure(what, result):
    lines = ["factpull: dmt %s export failed (exit %s)" % (what, _get(result, "exit_code"))]
    diagnostics = _get(result, "diagnostics")
    for d in diagnostics:
        lines.append(
            "  %s:%s: %s %s: %s"
            % (_get(d, "path"), _get(d, "line"), _get(d, "severity"), _get(d, "code"), _get(d, "message"))
        )
    if not diagnostics:
        for line in _get(result, "stderr").splitlines():
            if line:
                lines.append("  " + line)
    sys.stderr.write("".join(l + "\n" for l in lines))
    return 1


def _dbt_files(out, tmp, upgrade):
    manifest = {} if upgrade else _read_manifest(os.path.join(out, MANIFEST))
    new = _walk(tmp)

    def is_factpulls(rel):
        target = os.path.join(out, rel)
        return rel in manifest and os.path.isfile(target) and _sha256(target) == manifest[rel]

    if not upgrade:
        conflicts = sorted(
            rel for rel in new if os.path.exists(os.path.join(out, rel)) and not is_factpulls(rel)
        )
        if conflicts:
            sys.stderr.write(
                "factpull: not replacing files in %s that Factpull did not write or that changed since: %s\n"
                % (out, ", ".join(conflicts))
            )
            return 3

    hashes = {}
    for rel, src in new.items():
        target = os.path.join(out, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)
        hashes[rel] = _sha256(target)

    kept = []
    not_removed = []
    removed = []
    if upgrade:
        not_removed = [rel for rel in _walk(out) if rel not in new]
    else:
        for rel in manifest:
            if rel in new:
                continue
            target = os.path.join(out, rel)
            if is_factpulls(rel):
                os.remove(target)
                removed.append(rel)
                d = os.path.dirname(target)
                while d != out and not os.listdir(d):
                    os.rmdir(d)
                    d = os.path.dirname(d)
            elif os.path.exists(target):
                kept.append(rel)

    with open(os.path.join(out, MANIFEST), "w", encoding="utf-8") as f:
        f.write(json.dumps({"files": hashes}, sort_keys=True, indent=2) + "\n")

    lines = ["Wrote %s" % out]
    lines += ["Kept %s: changed since Factpull wrote it" % rel for rel in sorted(kept)]
    lines += [
        "Not removed %s: no manifest yet to tell whether Factpull wrote it" % rel
        for rel in sorted(not_removed)
    ]
    if removed:
        lines.append("Removed %d file(s) no longer exported: %s" % (len(removed), ", ".join(sorted(removed))))
    sys.stdout.write("".join(l + "\n" for l in lines))
    return 0


def main(argv, *, repo_root="."):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(USAGE)
        return 3
    what, opts = parsed

    fp_config = _load(repo_root, "fp-config")
    dmt_runner = _load(repo_root, "dmt-runner")

    try:
        workspace = fp_config.find_workspace(opts.get("--workspace", os.getcwd()))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as e:
        sys.stderr.write("factpull: %s\n" % e)
        return 3

    project_dir = _get(_get(config, "output"), "project_dir")
    if not os.path.isfile(os.path.join(project_dir, "dmt_project.yml")):
        sys.stderr.write("factpull: no model at %s; run factpull build first\n" % project_dir)
        return 3

    fmt = opts.get("--format", "mermaid")
    if "--out" in opts:
        out = os.path.abspath(opts["--out"])
    elif what == "erd":
        out = os.path.join(workspace, "exports", "erd." + EXTENSIONS[fmt])
    else:
        out = os.path.join(workspace, "exports", "dbt")

    dmt_command = os.environ.get(DMT_ENV, "dmt")

    if what == "erd":
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            result = dmt_runner.run_dmt(
                project_dir,
                ["erd", "export", "--format", fmt, "--out", out],
                dmt_command=dmt_command,
            )
        except dmt_runner.DmtNotFound as e:
            sys.stderr.write("factpull: %s\n" % e)
            return 3
        if not _get(result, "ok"):
            return _report_failure("erd", result)
        sys.stdout.write("Wrote %s\n" % out)
        return 0

    os.makedirs(out, exist_ok=True)
    upgrade = "--out" not in opts and not os.path.exists(os.path.join(out, MANIFEST))
    tmp = tempfile.mkdtemp()
    try:
        args = ["dbt", "export", "--out", tmp]
        if "--contracts" in opts:
            args.append("--contracts")
        try:
            result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command)
        except dmt_runner.DmtNotFound as e:
            sys.stderr.write("factpull: %s\n" % e)
            return 3
        if not _get(result, "ok"):
            return _report_failure("dbt", result)
        return _dbt_files(out, tmp, upgrade)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
