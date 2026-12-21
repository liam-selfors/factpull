"""The `factpull build` verb."""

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


def _g(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for fname in files:
            full = os.path.join(root, fname)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    h = hashlib.sha256()
    for rel, full in entries:
        h.update((rel + "\n" + _sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in _BUILD_KEYS):
        return None
    return data


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _read_tables(source, kind, tr, tf, trd, lr):
    """Return a list of (name, columns, rows, locate) for one source."""
    path = _g(source, "path")
    out = []
    if kind == "table":
        if os.path.splitext(path)[1].lower() == ".xlsx":
            for sheet in tr.list_sheets(path):
                tbl = tr.read_table(path, sheet)
                cols, lines = _g(tbl, "columns"), _g(tbl, "lines")
                out.append((_g(tbl, "name"), cols, _g(tbl, "rows"),
                            lambda i, j, cols=cols, lines=lines, sheet=sheet:
                            f"row {lines[i]}, column {cols[j]} of sheet {sheet}"))
        else:
            tbl = tr.read_table(path)
            cols, lines = _g(tbl, "columns"), _g(tbl, "lines")
            out.append((_g(tbl, "name"), cols, _g(tbl, "rows"),
                        lambda i, j, cols=cols, lines=lines: f"line {lines[i]}, column {cols[j]}"))
        return out
    if kind == "tree":
        flats = tf.flatten(trd.read_tree(path), _stem(path))
    else:
        flats = tf.flatten(_g(lr.read_log(path), "records"), _stem(path))
    for n, flat in enumerate(flats):
        cols, rows, pointers = _g(flat, "columns"), _g(flat, "rows"), _g(flat, "pointers")
        if kind == "log" and n == 0:
            idx = cols.index("log_line")
            locate = lambda i, j, cols=cols, rows=rows, idx=idx: f"line {rows[i][idx]}, field {cols[j]}"
        else:
            locate = lambda i, j, pointers=pointers: f"pointer {pointers[i][j]}"
        out.append((_g(flat, "name"), cols, rows, locate))
    return out


def _provenance(prow, entity, field_names, key_idx, offset, rows, source_id, locate):
    for i, row in enumerate(rows):
        key = "|".join(row[k] for k in key_idx)
        for j in range(offset, len(row)):
            cell = row[j]
            if cell is not None:
                yield prow(entity=entity, entity_key=key, field=field_names[j], source_id=source_id,
                           location=locate(i, j - offset), quote=cell, confidence=1.0)


def _report_dmt_failure(cmd, result):
    print(f"factpull: dmt {cmd} failed (exit {_g(result, 'exit_code')})", file=sys.stderr)
    for d in _g(result, "diagnostics"):
        print(f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} {_g(d, 'code')}: {_g(d, 'message')}",
              file=sys.stderr)


def main(argv, *, repo_root="."):
    args = list(argv[1:])
    workspace_arg = None
    force = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            force = True
            i += 1
        elif arg == "--workspace" and i + 1 < len(args):
            workspace_arg = args[i + 1]
            i += 2
        else:
            print(f"factpull: unexpected argument: {arg}", file=sys.stderr)
            return 3

    fpc = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    tr = _load("tabular-reader", repo_root)
    trd = _load("tree-reader", repo_root)
    tf = _load("tree-flattener", repo_root)
    lr = _load("log-reader", repo_root)
    tp = _load("table-profiler", repo_root)
    tm = _load("table-modeler", repo_root)
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    errors = (fpc.ConfigError, sd.DiscoveryError, tr.TableReadError, trd.TreeReadError,
              lr.LogReadError, dr.DmtNotFound)
    try:
        return _build(workspace_arg, force, repo_root, fpc, sd, cp, tr, trd, tf, lr, tp, tm, dw, dr, rl)
    except errors as e:
        print(f"factpull: {e}", file=sys.stderr)
        return 3


def _build(workspace_arg, force, repo_root, fpc, sd, cp, tr, trd, tf, lr, tp, tm, dw, dr, rl):
    # 1. Workspace
    workspace = fpc.find_workspace(workspace_arg or os.getcwd())
    config = fpc.load_config(workspace)
    ws = _g(config, "workspace")
    src_cfg = _g(config, "sources")
    out_cfg = _g(config, "output")
    model_cfg = _g(config, "model")
    ext_cfg = _g(config, "extract")
    target = _g(out_cfg, "target")
    project_dir = _g(out_cfg, "project_dir")
    duckdb_path = _g(out_cfg, "duckdb_path")
    postgres_url = _g(out_cfg, "postgres_url")
    run_dir = os.path.join(ws, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    ledger_dir = os.path.join(run_dir, "ledger")

    # 2. Sources
    sources = sd.discover(_g(src_cfg, "paths"), _g(src_cfg, "exclude"), ws, repo_root=repo_root)
    readable = []
    conv_sources = []
    skipped_count = 0
    for s in sorted(sources, key=lambda s: _g(s, "source_id")):
        kind = _g(s, "kind")
        if kind == "table":
            readable.append((s, "table"))
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(_g(s, "path"))[1].lower() in _TREE_EXTENSIONS:
            readable.append((s, "tree"))
        elif kind == "log":
            readable.append((s, "log"))
        else:
            skipped_count += 1

    if not readable and not conv_sources:
        print("factpull: no table or conversation sources found", file=sys.stderr)
        return 1

    # 2a. Up to date
    config_sha = _sha256_file(os.path.join(ws, "factpull.toml"))
    version = _factpull_version()
    if not force and os.path.exists(state_path):
        previous = _read_build_json(build_path)
        if previous is not None:
            scan = sd.compare(sources, state_path)
            if (not _g(scan, "new") and not _g(scan, "changed") and not _g(scan, "removed")
                    and previous["config_sha256"] == config_sha
                    and previous["ledger_sha256"] == _ledger_hash(ledger_dir)
                    and previous["factpull"] == version
                    and (target != "duckdb" or os.path.exists(duckdb_path))):
                print("Nothing changed since the last build")
                return 0

    # 3-5. Tables, profiles, model
    tables = []  # (source_id, name, columns, rows, locate)
    for s, kind in readable:
        for name, cols, rows, locate in _read_tables(s, kind, tr, tf, trd, lr):
            tables.append((_g(s, "source_id"), name, cols, rows, locate))

    profiles = []
    seen = set()
    for source_id, name, cols, rows, _locate in tables:
        profile = tp.profile_table(name, source_id, cols, rows)
        pname = _g(profile, "name")
        if pname in seen:
            n = 2
            candidate = tp.shorten_name(f"{pname}_{n}")
            while candidate in seen:
                n += 1
                candidate = tp.shorten_name(f"{pname}_{n}")
            profile = dataclasses.replace(profile, name=candidate)
            pname = candidate
        seen.add(pname)
        profiles.append(profile)

    table_model = None
    entity_types = []
    relationships = []
    if readable:
        rows_by_table = {_g(p, "name"): t[3] for p, t in zip(profiles, tables)}
        inclusions = tp.find_relationships(profiles, rows_by_table)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)
        entity_types = list(_g(table_model, "entity_types"))
        relationships = list(_g(table_model, "relationships"))
    model = table_model

    # 5a. Conversations
    conv = None
    if conv_sources:
        llm = _load("llm-client", repo_root)
        provider = _g(model_cfg, "provider")
        conv_tables = [{"source_id": t[0], "entity": _g(p, "name"), "columns": t[2], "rows": t[3]}
                       for p, t in zip(profiles, tables)]
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if provider == "none" else _g(model_cfg, "extract_model"),
                cache_dir=os.path.join(run_dir, "llm"),
                max_chars=_g(ext_cfg, "chunk_chars"),
                min_confidence=_g(ext_cfg, "min_confidence"),
                reserved=[_g(e, "name") for e in entity_types],
                passes=_g(ext_cfg, "passes"),
                ledger_dir=ledger_dir,
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=conv_tables,
                repo_root=repo_root,
            )
        except llm.LlmError as e:
            print(f"factpull: model call failed ({_g(e, 'category')}): {e}", file=sys.stderr)
            return 1
        conv_model = _g(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = dataclasses.replace(
                table_model,
                entity_types=entity_types + list(_g(conv_model, "entity_types")),
                relationships=relationships + list(_g(conv_model, "relationships")),
            )

    print(f"Read {len(tables)} table(s) from {len(readable)} source(s); "
          f"skipped {skipped_count} source(s) of other kinds")
    if conv is not None:
        rejected = _g(conv, "rejected")
        line = (f"Read {_g(conv, 'conversations')} conversation(s) with {_g(conv, 'messages')} message(s) "
                f"from {_g(conv, 'sources')} source(s); {_g(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected != 0:
            reasons = _g(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        print(line)
        ledger = _g(conv, "ledger")
        open_count = _g(ledger, "open")
        open_text = f"{open_count} open"
        if open_count != 0:
            kinds = _g(ledger, "open_by_kind")
            open_text += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        print(f"Discrepancies: {open_text}, {_g(ledger, 'accepted')} accepted, {_g(ledger, 'resolved')} resolved")
        for source_id, message in _g(conv, "skipped"):
            print(f"factpull: skipped {source_id}: {message}", file=sys.stderr)

    # 6. Project
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    all_entities = list(_g(model, "entity_types"))
    print(f"Model: {len(all_entities)} entities, {len(_g(model, 'relationships'))} relationships -> {project_dir}")

    # 7. Deploy
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.urlsplit(postgres_url).password
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password) if password else ""}
    for dmt_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dr.run_dmt(project_dir, dmt_args, dmt_command=dmt_command, env=env)
        if not _g(result, "ok"):
            _report_dmt_failure(dmt_args[0], result)
            return 1

    # 8. Load
    schema = "main" if target == "duckdb" else "public"
    batches = []
    for profile, table, entity in zip(profiles, tables, entity_types):
        source_id, _name, _cols, rows, locate = table
        ename = _g(entity, "name")
        fields = _g(entity, "fields")
        field_names = [_g(f, "name") for f in fields]
        offset = 0 if _g(profile, "primary_key") else 1
        if offset:
            batch_rows = [[str(n + 1)] + row for n, row in enumerate(rows)]
        else:
            batch_rows = rows
        key_idx = [field_names.index(k) for k in _g(entity, "primary_key")]
        batches.append(rl.RowBatch(
            entity=ename,
            columns=field_names,
            types=[_g(f, "type") for f in fields],
            rows=batch_rows,
            provenance=_provenance(rl.ProvenanceRow, ename, field_names, key_idx, offset,
                                   batch_rows, source_id, locate),
        ))
    if conv is not None:
        batches.extend(_g(conv, "batches"))
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as e:
        print(f"factpull: load failed: {e}", file=sys.stderr)
        return 1
    for entity in all_entities:
        name = _g(entity, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_g(result, "stdout"))
    if not _g(result, "ok"):
        print("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    # 10. State
    sd.save_state(sources, state_path)
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"config_sha256": config_sha, "factpull": version,
                            "ledger_sha256": _ledger_hash(ledger_dir)},
                           indent=2, sort_keys=True) + "\n")
    print("Build complete")
    return 0
