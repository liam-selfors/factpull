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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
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


def _init(args, repo_root):
    if len(args) > 1 or (args and args[0].startswith("-")):
        sys.stderr.write(_INIT_USAGE)
        return 3
    directory = args[0] if args else "."
    fp_config = _load("fp-config", repo_root)
    if os.path.exists(os.path.join(directory, "factpull.toml")):
        sys.stderr.write(f"factpull: factpull.toml already exists in {directory}\n")
        return 3
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(fp_config.default_config_text())
    os.makedirs(os.path.join(directory, "sources"), exist_ok=True)
    print(f"Created {directory}/factpull.toml")
    return 0


def _scan(args, repo_root):
    if args and not (len(args) == 2 and args[0] == "--workspace"):
        sys.stderr.write(_SCAN_USAGE)
        return 3
    start = args[1] if args else os.getcwd()
    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    try:
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"),
            _get(sources_cfg, "exclude"),
            workspace,
            repo_root=repo_root,
        )
        result = source_discovery.compare(sources, os.path.join(workspace, STATE_FILE))
    except (fp_config.ConfigError, source_discovery.DiscoveryError) as exc:
        sys.stderr.write(f"factpull: {exc}\n")
        return 3
    new = list(_get(result, "new"))
    changed = list(_get(result, "changed"))
    unchanged = list(_get(result, "unchanged"))
    removed = list(_get(result, "removed"))
    status_of = {}
    for sid in new:
        status_of[sid] = "new"
    for sid in changed:
        status_of[sid] = "changed"
    for sid in unchanged:
        status_of[sid] = "unchanged"
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        sid = _get(source, "source_id")
        print(f"{status_of[sid]} {_get(source, 'kind')} {sid}")
    for sid in removed:
        print(f"removed - {sid}")
    print(f"{len(new)} new, {len(changed)} changed, {len(unchanged)} unchanged, {len(removed)} removed")
    return 0


def main(argv, *, repo_root="."):
    verb = argv[0]
    args = list(argv[1:])
    if verb == "init":
        return _init(args, repo_root)
    return _scan(args, repo_root)
