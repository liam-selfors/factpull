"""The `factpull build` verb."""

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
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _ledger_hash(workspace):
    ledger = os.path.join(workspace, ".factpull", "ledger")
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger):
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    h = hashlib.sha256()
    for rel, full in entries:
        h.update((rel + "\n" + _sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _up_to_date(sd, sources, workspace, config):
    run_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    scan = sd.compare(sources, state_path)
    if _g(scan, "new") or _g(scan, "changed") or _g(scan, "removed"):
        return False
    try:
        with open(build_path, encoding="utf-8") as fh:
            info = json.loads(fh.read())
    except ValueError:
        return False
    if not isinstance(info, dict) or any(not isinstance(info.get(k), str) for k in _BUILD_KEYS):
        return False
    output = _g(config, "output")
    return (
        info["config_sha256"] == _sha256_file(os.path.join(workspace, "factpull.toml"))
        and info["ledger_sha256"] == _ledger_hash(workspace)
        and info["factpull"] == _version()
        and (_g(output, "target") != "duckdb" or os.path.exists(_g(output, "duckdb_path")))
    )


def _provenance(rl, entity, fields, offset, pk_idx, out_rows, columns, source_id, kind,
                sheet, pointers, line_idx):
    for n, out_row in enumerate(out_rows, 1):
        key = "|".join(out_row[k] for k in pk_idx)
        for j, column in enumerate(columns):
            cell = out_row[j + offset]
            if cell is None:
                continue
            if kind == "table":
                location = f"row {n}, column {column}"
                if sheet is not None:
                    location += f" of sheet {sheet}"
            elif line_idx is not None:
                location = f"line {out_row[line_idx + offset]}, field {column}"
            else:
                location = f"pointer {pointers[n - 1][j]}"
            yield rl.ProvenanceRow(entity=entity, entity_key=key, field=fields[j + offset],
                                   source_id=source_id, location=location, quote=cell,
                                   confidence=1.0)


def _print_failure(result):
    print(f"factpull: dmt {_g(result, 'args')[0]} failed (exit {_g(result, 'exit_code')})",
          file=sys.stderr)
    for d in _g(result, "diagnostics"):
        print(f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} {_g(d, 'code')}: "
              f"{_g(d, 'message')}", file=sys.stderr)


def _is_llm_error(exc):
    return any(c.__name__ == "LlmError" for c in type(exc).__mro__)


def main(argv, *, repo_root="."):
    ws_arg = None
    force = False
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--force":
            force = True
        elif arg == "--workspace" and i + 1 < len(argv):
            ws_arg = argv[i + 1]
            i += 1
        else:
            print(f"factpull: unexpected argument: {arg}", file=sys.stderr)
            return 3
        i += 1

    fc = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    tr = _load("tabular-reader", repo_root)
    trr = _load("tree-reader", repo_root)
    tf = _load("tree-flattener", repo_root)
    lr = _load("log-reader", repo_root)
    tp = _load("table-profiler", repo_root)
    tm = _load("table-modeler", repo_root)
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    errors = (fc.ConfigError, sd.DiscoveryError, tr.TableReadError, trr.TreeReadError,
              lr.LogReadError, dr.DmtNotFound)
    try:
        return _build(ws_arg, force, repo_root, fc, sd, cp, tr, trr, tf, lr, tp, tm, dw, dr, rl)
    except errors as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return 3


def _build(ws_arg, force, repo_root, fc, sd, cp, tr, trr, tf, lr, tp, tm, dw, dr, rl):
    # Step 1
    workspace = fc.find_workspace(ws_arg or os.getcwd())
    config = fc.load_config(workspace)
    output = _g(config, "output")
    extract = _g(config, "extract")
    model_cfg = _g(config, "model")
    sources_cfg = _g(config, "sources")
    run_dir = os.path.join(workspace, ".factpull")

    # Step 2
    sources = sd.discover(_g(sources_cfg, "paths"), _g(sources_cfg, "exclude"), workspace,
                          repo_root=repo_root)
    read_sources = []
    conv_sources = []
    skipped = 0
    for src in sources:
        kind = _g(src, "kind")
        ext = os.path.splitext(os.path.basename(_g(src, "path")))[1].lower()
        if kind == "table":
            read_sources.append((src, "table"))
        elif cp.is_conversation_source(src):
            conv_sources.append(src)
        elif kind == "tree" and ext in _TREE_EXTENSIONS:
            read_sources.append((src, "tree"))
        elif kind == "log":
            read_sources.append((src, "log"))
        else:
            skipped += 1
    if not read_sources and not conv_sources:
        print("factpull: no table or conversation sources found", file=sys.stderr)
        return 1

    # Step 2a
    if not force and _up_to_date(sd, sources, workspace, config):
        print("Nothing changed since the last build")
        return 0

    # Step 3
    tables = []  # (source, kind, name, columns, rows, sheet, pointers, is_first_log)
    for src, kind in sorted(read_sources, key=lambda p: _g(p[0], "source_id")):
        path = _g(src, "path")
        base = os.path.basename(path)
        stem, ext = os.path.splitext(base)
        if kind == "table":
            if ext.lower() == ".xlsx":
                for sheet in tr.list_sheets(path):
                    t = tr.read_table(path, sheet)
                    tables.append((src, kind, _g(t, "name"), _g(t, "columns"), _g(t, "rows"),
                                   sheet, None, False))
            else:
                t = tr.read_table(path)
                tables.append((src, kind, _g(t, "name"), _g(t, "columns"), _g(t, "rows"),
                               None, None, False))
        else:
            if kind == "tree":
                flats = tf.flatten(trr.read_tree(path), stem)
            else:
                flats = tf.flatten(_g(lr.read_log(path), "records"), stem)
            for idx, ft in enumerate(flats):
                tables.append((src, kind, _g(ft, "name"), _g(ft, "columns"), _g(ft, "rows"),
                               None, _g(ft, "pointers"), kind == "log" and idx == 0))

    # Steps 4 and 5
    profiles = []
    table_model = None
    if read_sources:
        seen = set()
        rows_by_table = {}
        for src, _kind, name, columns, rows, _s, _p, _f in tables:
            profile = tp.profile_table(name, _g(src, "source_id"), columns, rows)
            pname = _g(profile, "name")
            if pname in seen:
                n = 2
                while f"{pname}_{n}" in seen:
                    n += 1
                pname = f"{pname}_{n}"
                if isinstance(profile, dict):
                    profile["name"] = pname
                else:
                    profile.name = pname
            seen.add(pname)
            profiles.append(profile)
            rows_by_table[pname] = rows
        inclusions = tp.find_relationships(profiles, rows_by_table)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # Step 5a
    model = table_model
    conv = None
    if conv_sources:
        reserved = [_g(e, "name") for e in _g(table_model, "entity_types")] if table_model else []
        conv_tables = [
            {"source_id": _g(src, "source_id"), "entity": _g(profile, "name"),
             "columns": columns, "rows": rows}
            for (src, _k, _n, columns, rows, _s, _p, _f), profile in zip(tables, profiles)
        ]
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _g(model_cfg, "provider") == "none" else _g(model_cfg, "extract_model"),
                cache_dir=os.path.join(run_dir, "llm"),
                max_chars=_g(extract, "chunk_chars"),
                min_confidence=_g(extract, "min_confidence"),
                reserved=reserved,
                passes=_g(extract, "passes"),
                ledger_dir=os.path.join(run_dir, "ledger"),
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=conv_tables,
                repo_root=repo_root,
            )
        except Exception as exc:
            if not _is_llm_error(exc):
                raise
            print(f"factpull: model call failed ({getattr(exc, 'category')}): {exc}",
                  file=sys.stderr)
            return 1
        conv_model = _g(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = type(table_model)(
                entity_types=list(_g(table_model, "entity_types")) + list(_g(conv_model, "entity_types")),
                relationships=list(_g(table_model, "relationships")) + list(_g(conv_model, "relationships")),
            )

    print(f"Read {len(tables)} table(s) from {len(read_sources)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _g(conv, "rejected")
        line = (f"Read {_g(conv, 'conversations')} conversation(s) with {_g(conv, 'messages')} "
                f"message(s) from {_g(conv, 'sources')} source(s); {_g(conv, 'facts')} fact(s) "
                f"kept, {rejected} rejected")
        if rejected != 0:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _g(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _g(conv, "ledger")
        open_count = _g(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count != 0:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _g(ledger, "open_by_kind").items()) + ")"
        line += f", {_g(ledger, 'accepted')} accepted, {_g(ledger, 'resolved')} resolved"
        print(line)
        for sid, message in _g(conv, "skipped"):
            print(f"factpull: skipped {sid}: {message}", file=sys.stderr)

    # Step 6
    target = _g(output, "target")
    project_dir = _g(output, "project_dir")
    duckdb_path = _g(output, "duckdb_path")
    postgres_url = _g(output, "postgres_url")
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = list(_g(model, "entity_types"))
    print(f"Model: {len(entity_types)} entities, {len(_g(model, 'relationships'))} "
          f"relationships -> {project_dir}")

    # Step 7
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _g(result, "ok"):
            _print_failure(result)
            return 1

    # Step 8
    batches = []
    if table_model is not None:
        entities = {_g(e, "name"): e for e in _g(table_model, "entity_types")}
        for (src, kind, _n, columns, rows, sheet, pointers, first_log), profile in zip(tables, profiles):
            entity = entities[_g(profile, "name")]
            ename = _g(entity, "name")
            fields = [_g(f, "name") for f in _g(entity, "fields")]
            types = [_g(f, "type") for f in _g(entity, "fields")]
            offset = 0 if _g(profile, "primary_key") else 1
            if offset:
                out_rows = [[str(n)] + list(row) for n, row in enumerate(rows, 1)]
            else:
                out_rows = [list(row) for row in rows]
            pk_idx = [fields.index(k) for k in _g(entity, "primary_key")]
            line_idx = list(columns).index("log_line") if first_log else None
            batches.append(rl.RowBatch(
                entity=ename, columns=fields, types=types, rows=out_rows,
                provenance=_provenance(rl, ename, fields, offset, pk_idx, out_rows, columns,
                                       _g(src, "source_id"), kind, sheet, pointers, line_idx),
            ))
    if conv is not None:
        batches.extend(_g(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as exc:
        print(f"factpull: load failed: {exc}", file=sys.stderr)
        return 1
    for e in entity_types:
        name = _g(e, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    # Step 9
    result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_g(result, "stdout"))
    if not _g(result, "ok"):
        print("Build finished with failing tests")
        _print_failure(result)
        return 1
    print("Build complete")

    # Step 10
    sd.save_state(sources, os.path.join(run_dir, "state.json"))
    info = {
        "config_sha256": _sha256_file(os.path.join(workspace, "factpull.toml")),
        "factpull": _version(),
        "ledger_sha256": _ledger_hash(workspace),
    }
    with open(os.path.join(run_dir, "build.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    return 0
