"""The `factpull build` verb."""

import dataclasses
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import sys
import urllib.parse
from datetime import datetime, timezone

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    module = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, module + ".py"))
    existing = sys.modules.get(module)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger_dir):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    h = hashlib.sha256()
    for rel, full in sorted(entries):
        h.update((rel + "\n").encode("utf-8"))
        h.update((_sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _up_to_date(sd, sources, state_path, build_path, config_hash, ledger_hash,
                version, target, duckdb_path):
    if not (os.path.isfile(state_path) and os.path.isfile(build_path)):
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    try:
        with open(build_path, encoding="utf-8") as f:
            info = json.load(f)
    except ValueError:
        return False
    if not isinstance(info, dict):
        return False
    if info.get("config_sha256") != config_hash:
        return False
    if info.get("ledger_sha256") != ledger_hash:
        return False
    if info.get("factpull") != version:
        return False
    if target == "duckdb" and not os.path.exists(duckdb_path):
        return False
    return True


def _line_loc(lines, columns):
    return lambda r, c: f"line {lines[r]}, column {columns[c]}"


def _sheet_loc(lines, columns, sheet):
    return lambda r, c: f"row {lines[r]}, column {columns[c]} of sheet {sheet}"


def _pointer_loc(pointers):
    return lambda r, c: f"pointer {pointers[r][c]}"


def _log_loc(rows, columns, li):
    return lambda r, c: f"line {rows[r][li]}, field {columns[c]}"


def _flat_entries(flat_tables, source_id, first_locator):
    out = []
    for i, ft in enumerate(flat_tables):
        columns = _get(ft, "columns")
        rows = _get(ft, "rows")
        if i == 0 and first_locator is not None:
            locate = first_locator(rows, columns)
        else:
            locate = _pointer_loc(_get(ft, "pointers"))
        out.append({"source_id": source_id, "name": _get(ft, "name"),
                    "columns": columns, "rows": rows, "locate": locate})
    return out


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _provenance(pr_cls, entity, fields, offset, key_idx, rows, source_id, locate):
    for r, row in enumerate(rows):
        key = "|".join(row[i] for i in key_idx)
        for c in range(offset, len(row)):
            cell = row[c]
            if cell is not None:
                yield pr_cls(entity=entity, entity_key=key, field=fields[c],
                             source_id=source_id, location=locate(r, c - offset),
                             quote=cell, confidence=1.0)


def _combine(a, b):
    entity_types = list(_get(a, "entity_types")) + list(_get(b, "entity_types"))
    relationships = list(_get(a, "relationships")) + list(_get(b, "relationships"))
    if isinstance(a, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return dataclasses.replace(a, entity_types=entity_types, relationships=relationships)


def _dmt_failed(result, cmd):
    print(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})", file=sys.stderr)
    for d in _get(result, "diagnostics"):
        print(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
              f"{_get(d, 'code')}: {_get(d, 'message')}", file=sys.stderr)


def main(argv, *, repo_root="."):
    workspace_dir = None
    force = False
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--force":
            force = True
        elif a == "--workspace" and i + 1 < len(args):
            workspace_dir = args[i + 1]
            i += 1
        else:
            print(f"factpull: unknown argument: {a}", file=sys.stderr)
            return 3
        i += 1

    cfg = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    tr = _load("tabular-reader", repo_root)
    trr = _load("tree-reader", repo_root)
    tf = _load("tree-flattener", repo_root)
    lr = _load("log-reader", repo_root)
    tp = _load("table-profiler", repo_root)
    tm = _load("table-modeler", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    try:
        return _build(workspace_dir, force, repo_root, cfg, sd, tr, trr, tf, lr,
                      tp, tm, cp, dw, dr, rl)
    except (cfg.ConfigError, sd.DiscoveryError, tr.TableReadError,
            trr.TreeReadError, lr.LogReadError, dr.DmtNotFound) as e:
        print(f"factpull: {e}", file=sys.stderr)
        return 3
    except rl.LoadError as e:
        print(f"factpull: load failed: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        if any(c.__name__ == "LlmError" for c in type(e).__mro__):
            print(f"factpull: model call failed ({_get(e, 'category')}): {e}", file=sys.stderr)
            return 1
        raise


def _build(workspace_dir, force, repo_root, cfg, sd, tr, trr, tf, lr, tp, tm, cp, dw, dr, rl):
    # Step 1: workspace and config.
    workspace = cfg.find_workspace(workspace_dir or os.getcwd())
    config = cfg.load_config(workspace)
    c_sources = _get(config, "sources")
    c_model = _get(config, "model")
    c_extract = _get(config, "extract")
    c_output = _get(config, "output")
    project_dir = _get(c_output, "project_dir")
    target = _get(c_output, "target")
    duckdb_path = _get(c_output, "duckdb_path")
    postgres_url = _get(c_output, "postgres_url")

    # Step 2: sources.
    sources = sd.discover(_get(c_sources, "paths"), _get(c_sources, "exclude"),
                          workspace, repo_root=repo_root)
    data_sources = []
    conv_sources = []
    skipped_count = 0
    for s in sources:
        kind = _get(s, "kind")
        if kind == "table":
            data_sources.append(s)
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS:
            data_sources.append(s)
        elif kind == "log":
            data_sources.append(s)
        else:
            skipped_count += 1

    if not data_sources and not conv_sources:
        print("factpull: no table or conversation sources found", file=sys.stderr)
        return 1

    # Step 2a: up to date.
    fp_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    ledger_dir = os.path.join(fp_dir, "ledger")
    config_hash = _sha256_file(os.path.join(workspace, "factpull.toml"))
    version = _factpull_version()
    if not force and _up_to_date(sd, sources, state_path, build_path, config_hash,
                                 _ledger_hash(ledger_dir), version, target, duckdb_path):
        print("Nothing changed since the last build")
        return 0

    # Step 3: tables.
    tables = []
    for s in sorted(data_sources, key=lambda x: _get(x, "source_id")):
        kind = _get(s, "kind")
        path = _get(s, "path")
        source_id = _get(s, "source_id")
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tr.list_sheets(path):
                    t = tr.read_table(path, sheet)
                    columns = _get(t, "columns")
                    tables.append({"source_id": source_id, "name": _get(t, "name"),
                                   "columns": columns, "rows": _get(t, "rows"),
                                   "locate": _sheet_loc(_get(t, "lines"), columns, sheet)})
            else:
                t = tr.read_table(path)
                columns = _get(t, "columns")
                tables.append({"source_id": source_id, "name": _get(t, "name"),
                               "columns": columns, "rows": _get(t, "rows"),
                               "locate": _line_loc(_get(t, "lines"), columns)})
        elif kind == "tree":
            flat = tf.flatten(trr.read_tree(path), _stem(path))
            tables.extend(_flat_entries(flat, source_id, None))
        else:
            records = _get(lr.read_log(path), "records")
            flat = tf.flatten(records, _stem(path))
            tables.extend(_flat_entries(
                flat, source_id,
                lambda rows, columns: _log_loc(rows, columns, columns.index("log_line"))))

    # Steps 4 and 5: profiles and model.
    profiles = []
    table_model = None
    if data_sources:
        used = set()
        for t in tables:
            p = tp.profile_table(t["name"], t["source_id"], t["columns"], t["rows"])
            name = _get(p, "name")
            if name in used:
                n = 2
                while tp.shorten_name(f"{name}_{n}") in used:
                    n += 1
                name = tp.shorten_name(f"{name}_{n}")
                _set(p, "name", name)
            used.add(name)
            profiles.append(p)
        rows_by_table = {_get(p, "name"): t["rows"] for p, t in zip(profiles, tables)}
        inclusions = tp.find_relationships(profiles, rows_by_table)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # Step 5a: conversations.
    model = table_model
    conv = None
    if conv_sources:
        reserved = []
        if table_model is not None:
            reserved = [_get(e, "name") for e in _get(table_model, "entity_types")]
        conv_tables = [{"source_id": t["source_id"], "entity": _get(p, "name"),
                        "columns": t["columns"], "rows": t["rows"]}
                       for t, p in zip(tables, profiles)]
        conv = cp.build_conversations(
            conv_sources,
            model=None if _get(c_model, "provider") == "none" else _get(c_model, "extract_model"),
            cache_dir=os.path.join(fp_dir, "llm"),
            max_chars=_get(c_extract, "chunk_chars"),
            min_confidence=_get(c_extract, "min_confidence"),
            reserved=reserved,
            passes=_get(c_extract, "passes"),
            ledger_dir=ledger_dir,
            now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            tables=conv_tables,
            repo_root=repo_root,
        )
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)

    print(f"Read {len(tables)} table(s) from {len(data_sources)} source(s); "
          f"skipped {skipped_count} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected != 0:
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        open_text = f"{open_count} open"
        if open_count != 0:
            kinds = _get(ledger, "open_by_kind")
            open_text += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        print(f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
              f"{_get(ledger, 'resolved')} resolved")
        for source_id, message in _get(conv, "skipped"):
            print(f"factpull: skipped {source_id}: {message}", file=sys.stderr)

    # Step 6: project.
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    print(f"Model: {len(_get(model, 'entity_types'))} entities, "
          f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # Step 7: deploy.
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _dmt_failed(result, args[0])
            return 1

    # Step 8: load.
    batches = []
    if table_model is not None:
        for t, p, entity in zip(tables, profiles, _get(table_model, "entity_types")):
            fields = _get(entity, "fields")
            names = [_get(f, "name") for f in fields]
            types = [_get(f, "type") for f in fields]
            offset = 0 if _get(p, "primary_key") else 1
            if offset:
                rows = [[str(r + 1)] + row for r, row in enumerate(t["rows"])]
            else:
                rows = t["rows"]
            key_idx = [names.index(k) for k in _get(entity, "primary_key")]
            entity_name = _get(entity, "name")
            batches.append(rl.RowBatch(
                entity=entity_name, columns=names, types=types, rows=rows,
                provenance=_provenance(rl.ProvenanceRow, entity_name, names, offset,
                                       key_idx, rows, t["source_id"], t["locate"])))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    for entity in _get(model, "entity_types"):
        name = _get(entity, "name")
        print(f"Loaded {counts[name]} rows into {name}")

    # Step 9: test.
    test = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(test, "stdout"))
    if not _get(test, "ok"):
        print("Build finished with failing tests")
        _dmt_failed(test, "test")
        return 1

    # Step 10: state.
    sd.save_state(sources, state_path)
    info = {"config_sha256": config_hash, "factpull": version,
            "ledger_sha256": _ledger_hash(ledger_dir)}
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print("Build complete")
    return 0
