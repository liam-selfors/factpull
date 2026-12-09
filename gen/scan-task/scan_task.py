"""The `factpull init` and `factpull scan` verbs."""

import importlib.util
import os
import sys

STATE_FILE = ".factpull/state.json"

_INIT_USAGE = "factpull: usage: factpull init [DIR]\n"
_SCAN_USAGE = "factpull: usage: factpull scan [--workspace DIR]\n"


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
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


def _init(args, repo_root):
    if len(args) > 1 or (args and args[0].startswith("-")):
        sys.stderr.write(_INIT_USAGE)
        return 3
    target = args[0] if args else "."
    toml_path = os.path.join(target, "factpull.toml")
    if os.path.exists(toml_path):
        sys.stderr.write("factpull: factpull.toml already exists in %s\n" % target)
        return 3
    fp_config = _load("fp-config", repo_root)
    text = fp_config.default_config_text()
    os.makedirs(target, exist_ok=True)
    with open(toml_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.makedirs(os.path.join(target, "sources"), exist_ok=True)
    print("Created %s" % toml_path)
    return 0


def _scan(args, repo_root):
    if args and not (len(args) == 2 and args[0] == "--workspace"):
        sys.stderr.write(_SCAN_USAGE)
        return 3
    start = args[1] if args else os.getcwd()
    fp_config = _load("fp-config", repo_root)
    discovery = _load("source-discovery", repo_root)
    try:
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        sources = discovery.discover(
            _get(sources_cfg, "paths"),
            _get(sources_cfg, "exclude"),
            workspace,
            repo_root=repo_root,
        )
        result = discovery.compare(sources, os.path.join(workspace, STATE_FILE))
    except (fp_config.ConfigError, discovery.DiscoveryError) as exc:
        sys.stderr.write("factpull: %s\n" % str(exc))
        return 3
    new = list(_get(result, "new"))
    changed = list(_get(result, "changed"))
    unchanged = list(_get(result, "unchanged"))
    removed = list(_get(result, "removed"))
    new_set = set(new)
    changed_set = set(changed)
    lines = []
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        source_id = _get(source, "source_id")
        if source_id in new_set:
            status = "new"
        elif source_id in changed_set:
            status = "changed"
        else:
            status = "unchanged"
        lines.append("%s %s %s" % (status, _get(source, "kind"), source_id))
    for source_id in removed:
        lines.append("removed - %s" % source_id)
    lines.append(
        "%d new, %d changed, %d unchanged, %d removed"
        % (len(new), len(changed), len(unchanged), len(removed))
    )
    for line in lines:
        print(line)
    return 0


def main(argv, *, repo_root="."):
    verb = argv[0] if argv else None
    args = list(argv[1:])
    if verb == "init":
        return _init(args, repo_root)
    if verb == "scan":
        return _scan(args, repo_root)
    sys.stderr.write(_SCAN_USAGE)
    return 3
