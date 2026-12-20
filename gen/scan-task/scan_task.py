"""The `factpull init` and `factpull scan` verbs."""

import importlib.util
import os
import sys

STATE_FILE = ".factpull/state.json"


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(current) != "gen":
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return os.path.dirname(current)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _init(args, repo_root):
    if len(args) > 1 or (args and args[0].startswith("-")):
        print("factpull: usage: factpull init [DIR]", file=sys.stderr)
        return 3
    directory = args[0] if args else "."
    os.makedirs(directory, exist_ok=True)
    config_path = os.path.join(directory, "factpull.toml")
    if os.path.exists(config_path):
        print(
            "factpull: factpull.toml already exists in %s" % directory,
            file=sys.stderr,
        )
        return 3
    fp_config = _load("fp-config", repo_root)
    with open(config_path, "w", encoding="utf-8") as handle:
        handle.write(fp_config.default_config_text())
    os.makedirs(os.path.join(directory, "sources"), exist_ok=True)
    print("Created %s/factpull.toml" % directory)
    return 0


def _scan(args, repo_root):
    if not args:
        start = "."
    elif len(args) == 2 and args[0] == "--workspace":
        start = args[1]
    else:
        print("factpull: usage: factpull scan [--workspace DIR]", file=sys.stderr)
        return 3
    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    try:
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_config = _get(config, "sources")
        sources = source_discovery.discover(
            _get(sources_config, "paths"),
            _get(sources_config, "exclude"),
            workspace,
            repo_root=repo_root,
        )
        result = source_discovery.compare(
            sources, os.path.join(workspace, STATE_FILE)
        )
    except (fp_config.ConfigError, source_discovery.DiscoveryError) as error:
        print("factpull: %s" % error, file=sys.stderr)
        return 3
    new = _get(result, "new")
    changed = _get(result, "changed")
    unchanged = _get(result, "unchanged")
    removed = _get(result, "removed")
    status = {}
    for source_id in new:
        status[source_id] = "new"
    for source_id in changed:
        status[source_id] = "changed"
    for source_id in unchanged:
        status[source_id] = "unchanged"
    for source in sorted(sources, key=lambda item: _get(item, "source_id")):
        source_id = _get(source, "source_id")
        print("%s %s %s" % (status[source_id], _get(source, "kind"), source_id))
    for source_id in removed:
        print("removed - %s" % source_id)
    print(
        "%d new, %d changed, %d unchanged, %d removed"
        % (len(new), len(changed), len(unchanged), len(removed))
    )
    return 0


def main(argv, *, repo_root="."):
    if argv[0] == "init":
        return _init(argv[1:], repo_root)
    return _scan(argv[1:], repo_root)
