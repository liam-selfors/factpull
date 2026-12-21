"""The `factpull build` verb: tables, trees, logs and conversations into a dmt project."""

import dataclasses
import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")
_BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent
    return os.path.dirname(here)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _with(obj, **changes):
    if isinstance(obj, dict):
        new = dict(obj)
        new.update(changes)
        return new
    return dataclasses.replace(obj, **changes)


def _err(text):
    print(text, file=sys.stderr)


# ---------------------------------------------------------------------------
# Arguments and hashes
# ---------------------------------------------------------------------------

def _parse_args(argv):
    if list(argv[:1]) != ["build"]:
        raise ValueError("expected the build command")
    args = list(argv[1:])
    workspace = None
    force = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            force = True
            i += 1
        elif arg == "--workspace" and i + 1 < len(args):
            workspace = args[i + 1]
            i += 2
        else:
            raise ValueError(f"bad argument: {arg}")
    return workspace, force


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger_dir):
        for filename in filenames:
            full = os.path.join(dirpath, filename)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    digest = hashlib.sha256()
    for rel, full in entries:
        digest.update((rel + "\n").encode("utf-8"))
        digest.update((_file_sha256(full) + "\n").encode("utf-8"))
    return digest.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if not all(isinstance(data.get(key), str) for key in _BUILD_KEYS):
        return None
    return data


def _up_to_date(sd, sources, run_dir, config_sha, version, output):
    state_path = os.path.join(run_dir, "state.json")
    build = _read_build_json(os.path.join(run_dir, "build.json"))
    if not os.path.isfile(state_path) or build is None:
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    return (
        build["config_sha256"] == config_sha
        and build["ledger_sha256"] == _ledger_hash(os.path.join(run_dir, "ledger"))
        and build["factpull"] == version
        and (_get(output, "target") != "duckdb" or os.path.exists(_get(output, "duckdb_path")))
    )


# ---------------------------------------------------------------------------
# Locations and provenance
# ---------------------------------------------------------------------------

def _delimited_locator(lines):
    return lambda i, j, names: f"line {lines[i]}, column {names[j]}"


def _sheet_locator(lines, sheet):
    return lambda i, j, names: f"row {lines[i]}, column {names[j]} of sheet {sheet}"


def _pointer_locator(pointers):
    return lambda i, j, names: f"pointer {pointers[i][j]}"


def _log_locator(rows, index):
    return lambda i, j, names: f"line {rows[i][index]}, field {names[j]}"


def _provenance(row_cls, entity, rows, offset, field_names, source_names, key_idx, source_id, locate):
    for i, row in enumerate(rows):
        key = "|".join(row[k] for k in key_idx)
        for j, field in enumerate(field_names):
            cell = row[offset + j]
            if cell is not None:
                yield row_cls(
                    entity=entity,
                    entity_key=key,
                    field=field,
                    source_id=source_id,
                    location=locate(i, j, source_names),
                    quote=cell,
                    confidence=1.0,
                )


def _table_batch(rl, entry, profile, entity_type):
    entity = _get(entity_type, "name")
    fields = _get(entity_type, "fields")
    names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    if surrogate:
        rows = [[str(i + 1)] + list(row) for i, row in enumerate(entry["rows"])]
    else:
        rows = entry["rows"]
    key_idx = [names.index(k) for k in _get(entity_type, "primary_key")]
    source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
    provenance = _provenance(
        rl.ProvenanceRow, entity, rows, offset, names[offset:], source_names,
        key_idx, entry["source_id"], entry["locate"],
    )
    return rl.RowBatch(entity=entity, columns=names, types=types, rows=rows, provenance=provenance)


# ---------------------------------------------------------------------------
# Reading tables
# ---------------------------------------------------------------------------

def _read_tables(sources, repo_root):
    tabular = _load("tabular-reader", repo_root)
    tree_reader = _load("tree-reader", repo_root)
    log_reader = _load("log-reader", repo_root)
    flattener = _load("tree-flattener", repo_root)
    errors = (tabular.TableReadError, tree_reader.TreeReadError, log_reader.LogReadError)
    entries = []

    def add_table(source_id, table, locate):
        entries.append({
            "source_id": source_id,
            "name": _get(table, "name"),
            "columns": _get(table, "columns"),
            "rows": _get(table, "rows"),
            "locate": locate,
        })

    try:
        for source, tag in sorted(sources, key=lambda pair: _get(pair[0], "source_id")):
            source_id = _get(source, "source_id")
            path = _get(source, "path")
            stem = os.path.splitext(os.path.basename(path))[0]
            if tag == "table":
                if os.path.splitext(path)[1].lower() == ".xlsx":
                    for sheet in tabular.list_sheets(path):
                        table = tabular.read_table(path, sheet)
                        add_table(source_id, table, _sheet_locator(_get(table, "lines"), sheet))
                else:
                    table = tabular.read_table(path)
                    add_table(source_id, table, _delimited_locator(_get(table, "lines")))
            elif tag == "tree":
                for flat in flattener.flatten(tree_reader.read_tree(path), stem):
                    add_table(source_id, flat, _pointer_locator(_get(flat, "pointers")))
            else:
                records = _get(log_reader.read_log(path), "records")
                for index, flat in enumerate(flattener.flatten(records, stem)):
                    if index == 0:
                        rows = _get(flat, "rows")
                        locate = _log_locator(rows, _get(flat, "columns").index("log_line"))
                    else:
                        locate = _pointer_locator(_get(flat, "pointers"))
                    add_table(source_id, flat, locate)
    except errors as exc:
        return None, str(exc)
    return entries, None


# ---------------------------------------------------------------------------
# dmt
# ---------------------------------------------------------------------------

def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for diag in _get(result, "diagnostics"):
        _err(
            f"  {_get(diag, 'path')}:{_get(diag, 'line')}: "
            f"{_get(diag, 'severity')} {_get(diag, 'code')}: {_get(diag, 'message')}"
        )


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv, *, repo_root="."):
    try:
        workspace_arg, force = _parse_args(argv)
    except ValueError as exc:
        _err(f"factpull: {exc}")
        return 3

    # Step 1: workspace and configuration.
    fp_config = _load("fp-config", repo_root)
    try:
        workspace = fp_config.find_workspace(workspace_arg or os.getcwd())
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        _err(f"factpull: {exc}")
        return 3
    sources_cfg = _get(config, "sources")
    output = _get(config, "output")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    run_dir = os.path.join(workspace, ".factpull")
    ledger_dir = os.path.join(run_dir, "ledger")

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
        )
    except sd.DiscoveryError as exc:
        _err(f"factpull: {exc}")
        return 3
    cp = _load("conversation-pipeline", repo_root)
    table_like = []
    conv_sources = []
    skipped_count = 0
    for source in sources:
        kind = _get(source, "kind")
        ext = os.path.splitext(os.path.basename(_get(source, "path")))[1].lower()
        if kind == "table":
            table_like.append((source, "table"))
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        elif kind == "tree" and ext in _TREE_EXTENSIONS:
            table_like.append((source, "tree"))
        elif kind == "log":
            table_like.append((source, "log"))
        else:
            skipped_count += 1
    if not table_like and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    # Step 2a: up to date.
    config_sha = _file_sha256(os.path.join(workspace, "factpull.toml"))
    version = _factpull_version()
    if not force and _up_to_date(sd, sources, run_dir, config_sha, version, output):
        print("Nothing changed since the last build")
        return 0

    # Steps 3 to 5: tables, profiles, model.
    entries = []
    profiles = []
    table_model = None
    if table_like:
        entries, message = _read_tables(table_like, repo_root)
        if entries is None:
            _err(f"factpull: {message}")
            return 3
        profiler = _load("table-profiler", repo_root)
        used = set()
        rows_by_table = {}
        for entry in entries:
            profile = profiler.profile_table(
                entry["name"], entry["source_id"], entry["columns"], entry["rows"]
            )
            name = _get(profile, "name")
            if name in used:
                n = 2
                while f"{name}_{n}" in used:
                    n += 1
                name = f"{name}_{n}"
                _set(profile, "name", name)
            used.add(name)
            rows_by_table[name] = entry["rows"]
            profiles.append(profile)
        inclusions = profiler.find_relationships(profiles, rows_by_table)
        modeler = _load("table-modeler", repo_root)
        table_model = modeler.build_model(profiles, inclusions, repo_root=repo_root)

    model = table_model
    conv = None
    if conv_sources:
        # Step 5a: conversations.
        llm_client = _load("llm-client", repo_root)
        reserved = []
        if table_model is not None:
            reserved = [_get(et, "name") for et in _get(table_model, "entity_types")]
        tables = [
            {
                "source_id": entry["source_id"],
                "entity": _get(profile, "name"),
                "columns": entry["columns"],
                "rows": entry["rows"],
            }
            for entry, profile in zip(entries, profiles)
        ]
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        provider = _get(model_cfg, "provider")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if provider == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(run_dir, "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=ledger_dir,
                now=now,
                tables=tables,
                repo_root=repo_root,
            )
        except llm_client.LlmError as exc:
            _err(f"factpull: model call failed ({exc.category}): {exc}")
            return 1
        conv_model = _get(conv, "model")
        if model is None:
            model = conv_model
        else:
            model = _with(
                table_model,
                entity_types=list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types")),
                relationships=list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships")),
            )

    print(
        f"Read {len(entries)} table(s) from {len(table_like)} source(s); "
        f"skipped {skipped_count} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} message(s) "
            f"from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, {rejected} rejected"
        )
        if rejected:
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count:
            kinds = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for source_id, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # Step 6: project.
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    writer = _load("dmt-writer", repo_root)
    writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = _get(model, "entity_types")
    print(
        f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships "
        f"-> {project_dir}"
    )

    # Step 7: deploy.
    runner = _load("dmt-runner", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    try:
        for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _report_dmt_failure(args[0], result)
                return 1
    except runner.DmtNotFound as exc:
        _err(f"factpull: {exc}")
        return 3

    # Step 8: load.
    rl = _load("record-loader", repo_root)
    batches = []
    if table_model is not None:
        for entry, profile, entity_type in zip(entries, profiles, _get(table_model, "entity_types")):
            batches.append(_table_batch(rl, entry, profile, entity_type))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as exc:
        _err(f"factpull: load failed: {exc}")
        return 1
    for entity_type in entity_types:
        name = _get(entity_type, "name")
        print(f"Loaded {counts[name]} rows into {name}")

    # Step 9: test.
    try:
        test = runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except runner.DmtNotFound as exc:
        _err(f"factpull: {exc}")
        return 3
    sys.stdout.write(_get(test, "stdout"))
    if not _get(test, "ok"):
        print("Build finished with failing tests")
        _report_dmt_failure("test", test)
        return 1

    # Step 10: state.
    sd.save_state(sources, os.path.join(run_dir, "state.json"))
    build = {
        "config_sha256": config_sha,
        "factpull": version,
        "ledger_sha256": _ledger_hash(ledger_dir),
    }
    with open(os.path.join(run_dir, "build.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(build, indent=2, sort_keys=True) + "\n")
    print("Build complete")
    return 0
