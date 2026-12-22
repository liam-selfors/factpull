"""The `export` verb: export an ERD or dbt YAML from the dmt project."""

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
    "[--workspace DIR]"
)

MANIFEST_NAME = ".factpull-dbt.json"


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.abspath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    mod_file = getattr(mod, "__file__", None) if mod is not None else None
    if mod_file and os.path.realpath(mod_file) == os.path.realpath(path):
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _parse(argv):
    if len(argv) < 2 or argv[1] not in ("erd", "dbt"):
        return None
    what = argv[1]
    if what == "erd":
        valued = {"--format", "--out", "--workspace"}
        flags = set()
    else:
        valued = {"--out", "--workspace"}
        flags = {"--contracts"}
    opts = {}
    i = 2
    while i < len(argv):
        a = argv[i]
        if a in opts:
            return None
        if a in flags:
            opts[a] = True
            i += 1
        elif a in valued:
            if i + 1 >= len(argv):
                return None
            opts[a] = argv[i + 1]
            i += 2
        else:
            return None
    if opts.get("--format", "mermaid") not in EXTENSIONS:
        return None
    return what, opts


def _err(text):
    print(text, file=sys.stderr)


def _report_failure(what, result):
    _err(f"factpull: dmt {what} export failed (exit {_get(result, 'exit_code')})")
    diagnostics = _get(result, "diagnostics")
    for d in diagnostics:
        _err(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}"
        )
    if not diagnostics:
        for line in _get(result, "stderr").splitlines():
            if line:
                _err("  " + line)


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _valid_rel(rel):
    if "\\" in rel:
        return False
    for part in rel.split("/"):
        if part in ("", ".", ".."):
            return False
    return True


def _read_manifest(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    files = data.get("files")
    if not isinstance(files, dict):
        return {}
    if not all(isinstance(v, str) for v in files.values()):
        return {}
    return {k: v for k, v in files.items() if _valid_rel(k)}


def _walk(root):
    found = []
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(dirpath, name)
            found.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return sorted(found)


def _full(out, rel):
    return os.path.join(out, *rel.split("/"))


def _sync(t, out, default_out):
    manifest_path = os.path.join(out, MANIFEST_NAME)
    upgrade = default_out and not os.path.exists(manifest_path)
    manifest = _read_manifest(manifest_path)

    def is_factpulls(rel):
        full = _full(out, rel)
        return rel in manifest and os.path.isfile(full) and _sha(full) == manifest[rel]

    new_files = _walk(t)
    new_set = set(new_files)

    if not upgrade:
        conflicts = [
            r for r in new_files
            if os.path.exists(_full(out, r)) and not is_factpulls(r)
        ]
        if conflicts:
            _err(
                f"factpull: not replacing files in {out} that Factpull did not write "
                f"or that changed since: {', '.join(sorted(conflicts))}"
            )
            return 3

    kept = []
    not_removed = []
    removed = []
    if upgrade:
        not_removed = [r for r in _walk(out) if r not in new_set]
    else:
        for rel in manifest:
            if rel in new_set:
                continue
            full = _full(out, rel)
            if is_factpulls(rel):
                os.remove(full)
                removed.append(rel)
                d = os.path.dirname(full)
                while d != out and not os.listdir(d):
                    os.rmdir(d)
                    d = os.path.dirname(d)
            elif os.path.exists(full):
                kept.append(rel)

    hashes = {}
    for rel in new_files:
        src = _full(t, rel)
        dest = _full(out, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        hashes[rel] = _sha(src)

    with open(manifest_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"files": hashes}, indent=2, sort_keys=True) + "\n")

    print(f"Wrote {out}")
    for rel in sorted(kept):
        print(f"Kept {rel}: changed since Factpull wrote it")
    for rel in sorted(not_removed):
        print(f"Not removed {rel}: written before Factpull kept a manifest")
    if removed:
        print(f"Removed {len(removed)} file(s) no longer exported: {', '.join(sorted(removed))}")
    return 0


def main(argv, *, repo_root="."):
    parsed = _parse(argv)
    if parsed is None:
        _err(USAGE)
        return 3
    what, opts = parsed

    fpc = _load(repo_root, "fp-config")
    dr = _load(repo_root, "dmt-runner")

    try:
        workspace = fpc.find_workspace(opts.get("--workspace", os.getcwd()))
        config = fpc.load_config(workspace)
    except fpc.ConfigError as e:
        _err(f"factpull: {e}")
        return 3

    project_dir = _get(_get(config, "output"), "project_dir")
    if not os.path.isfile(os.path.join(project_dir, "dmt_project.yml")):
        _err(f"factpull: no model at {project_dir}; run factpull build first")
        return 3

    fmt = opts.get("--format", "mermaid")
    if "--out" in opts:
        path = os.path.abspath(opts["--out"])
    elif what == "erd":
        path = os.path.join(workspace, "exports", "erd." + EXTENSIONS[fmt])
    else:
        path = os.path.join(workspace, "exports", "dbt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if what == "dbt":
        os.makedirs(path, exist_ok=True)

    dmt_command = os.environ.get(DMT_ENV, "dmt")

    if what == "erd":
        try:
            result = dr.run_dmt(
                project_dir,
                ["erd", "export", "--format", fmt, "--out", path],
                dmt_command=dmt_command,
            )
        except dr.DmtNotFound as e:
            _err(f"factpull: {e}")
            return 3
        if not _get(result, "ok"):
            _report_failure("erd", result)
            return 1
        print(f"Wrote {path}")
        return 0

    t = tempfile.mkdtemp()
    try:
        args = ["dbt", "export", "--out", t]
        if opts.get("--contracts"):
            args.append("--contracts")
        try:
            result = dr.run_dmt(project_dir, args, dmt_command=dmt_command)
        except dr.DmtNotFound as e:
            _err(f"factpull: {e}")
            return 3
        if not _get(result, "ok"):
            _report_failure("dbt", result)
            return 1
        return _sync(t, path, "--out" not in opts)
    finally:
        shutil.rmtree(t, ignore_errors=True)
