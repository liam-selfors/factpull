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

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")
_BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")


class _ArgError(Exception):
    pass


# ---------------------------------------------------------------- loading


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
    module = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module + ".py")
    existing = sys.modules.get(module)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


# ---------------------------------------------------------------- helpers


def _out(line):
    print(line, flush=True)


def _err(line):
    sys.stdout.flush()
    print(line, file=sys.stderr, flush=True)


def _parse_args(argv):
    if not argv or argv[0] != "build":
        raise _ArgError("bad argument: expected 'build'")
    workspace = None
    force = False
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--force":
            force = True
        elif arg == "--workspace" and i + 1 < len(argv):
            workspace = argv[i + 1]
            i += 1
        else:
            raise _ArgError(f"bad argument: {arg}")
        i += 1
    return workspace, force


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger_dir):
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    h = hashlib.sha256()
    for rel, full in entries:
        h.update((rel + "\n" + _file_sha256(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if not all(isinstance(data.get(k), str) for k in _BUILD_KEYS):
        return None
    return data


def _merge_models(a, b):
    ets = list(_g(a, "entity_types")) + list(_g(b, "entity_types"))
    rels = list(_g(a, "relationships")) + list(_g(b, "relationships"))
    if isinstance(a, dict):
        return {**a, "entity_types": ets, "relationships": rels}
    return dataclasses.replace(a, entity_types=ets, relationships=rels)


def _provenance(rl, entity, field_names, off, key_idx, table):
    source_id = table["source_id"]
    columns = table["columns"]
    rows = table["rows"]
    kind = table["kind"]
    lines = table["lines"]
    pointers = table["pointers"]
    sheet = table["sheet"]
    log_idx = columns.index("log_line") if kind == "log" else None
    for i, row in enumerate(rows):
        full = [str(i + 1)] + list(row) if off else row
        entity_key = "|".join(str(full[k]) for k in key_idx)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            if kind == "delimited":
                location = f"line {lines[i]}, column {columns[j]}"
            elif kind == "excel":
                location = f"row {lines[i]}, column {columns[j]} of sheet {sheet}"
            elif kind == "log":
                location = f"line {row[log_idx]}, field {columns[j]}"
            else:
                location = f"pointer {pointers[i][j]}"
            yield rl.ProvenanceRow(
                entity=entity,
                entity_key=entity_key,
                field=field_names[j + off],
                source_id=source_id,
                location=location,
                quote=cell,
                confidence=1.0,
            )


def _table_batch(rl, entity_type, profile, table):
    name = _g(entity_type, "name")
    fields = list(_g(entity_type, "fields"))
    field_names = [_g(f, "name") for f in fields]
    types = [_g(f, "type") for f in fields]
    surrogate = not list(_g(profile, "primary_key"))
    off = 1 if surrogate else 0
    pk = list(_g(entity_type, "primary_key"))
    key_idx = [field_names.index(k) for k in pk]
    if surrogate:
        rows = [[str(i + 1)] + list(row) for i, row in enumerate(table["rows"])]
    else:
        rows = table["rows"]
    return rl.RowBatch(
        entity=name,
        columns=field_names,
        types=types,
        rows=rows,
        provenance=_provenance(rl, name, field_names, off, key_idx, table),
    )


def _dmt_failed(result):
    args = _g(result, "args")
    _err(f"factpull: dmt {args[0]} failed (exit {_g(result, 'exit_code')})")
    for d in _g(result, "diagnostics"):
        _err(
            f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} "
            f"{_g(d, 'code')}: {_g(d, 'message')}"
        )


# ---------------------------------------------------------------- main


def main(argv, *, repo_root="."):
    fpc = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    tab = _load("tabular-reader", repo_root)
    trr = _load("tree-reader", repo_root)
    trf = _load("tree-flattener", repo_root)
    lgr = _load("log-reader", repo_root)
    tp = _load("table-profiler", repo_root)
    tm = _load("table-modeler", repo_root)
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)
    mods = {
        "fpc": fpc, "sd": sd, "cp": cp, "tab": tab, "trr": trr, "trf": trf,
        "lgr": lgr, "tp": tp, "tm": tm, "dw": dw, "dr": dr, "rl": rl,
    }
    errors3 = (
        _ArgError,
        fpc.ConfigError,
        sd.DiscoveryError,
        tab.TableReadError,
        trr.TreeReadError,
        lgr.LogReadError,
        dr.DmtNotFound,
    )
    try:
        return _build(argv, repo_root, mods)
    except errors3 as e:
        _err(f"factpull: {e}")
        return 3
    except Exception as e:
        if any(c.__name__ == "LlmError" for c in type(e).__mro__):
            _err(f"factpull: model call failed ({getattr(e, 'category')}): {e}")
            return 1
        raise


def _build(argv, repo_root, m):
    fpc, sd, cp = m["fpc"], m["sd"], m["cp"]
    tp, tm, dw, dr, rl = m["tp"], m["tm"], m["dw"], m["dr"], m["rl"]

    ws_arg, force = _parse_args(argv)

    # 1. Workspace
    workspace = fpc.find_workspace(ws_arg if ws_arg is not None else os.getcwd())
    config = fpc.load_config(workspace)
    sources_cfg = _g(config, "sources")
    model_cfg = _g(config, "model")
    extract_cfg = _g(config, "extract")
    output_cfg = _g(config, "output")
    target = _g(output_cfg, "target")
    duckdb_path = _g(output_cfg, "duckdb_path")
    postgres_url = _g(output_cfg, "postgres_url")
    project_dir = _g(output_cfg, "project_dir")

    # 2. Sources
    sources = sd.discover(
        _g(sources_cfg, "paths"), _g(sources_cfg, "exclude"), workspace, repo_root=repo_root
    )
    table_srcs, tree_srcs, log_srcs, conv_srcs = [], [], [], []
    skipped = 0
    for s in sources:
        kind = _g(s, "kind")
        ext = os.path.splitext(os.path.basename(_g(s, "path")))[1].lower()
        if kind == "table":
            table_srcs.append(s)
        elif cp.is_conversation_source(s):
            conv_srcs.append(s)
        elif kind == "tree" and ext in _TREE_EXTS:
            tree_srcs.append(s)
        elif kind == "log":
            log_srcs.append(s)
        else:
            skipped += 1
    data_srcs = sorted(
        [(s, "table") for s in table_srcs]
        + [(s, "tree") for s in tree_srcs]
        + [(s, "log") for s in log_srcs],
        key=lambda p: _g(p[0], "source_id"),
    )
    if not data_srcs and not conv_srcs:
        _err("factpull: no table or conversation sources found")
        return 1

    # 2a. Up to date
    run_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    ledger_dir = os.path.join(run_dir, "ledger")
    config_sha = _file_sha256(os.path.join(workspace, "factpull.toml"))
    version = _factpull_version()
    if not force and os.path.isfile(state_path) and os.path.isfile(build_path):
        info = _read_build_json(build_path)
        scan = sd.compare(sources, state_path)
        if (
            info is not None
            and not _g(scan, "new")
            and not _g(scan, "changed")
            and not _g(scan, "removed")
            and info["config_sha256"] == config_sha
            and info["ledger_sha256"] == _ledger_hash(ledger_dir)
            and info["factpull"] == version
            and (target != "duckdb" or os.path.exists(duckdb_path))
        ):
            _out("Nothing changed since the last build")
            return 0

    # 3. Tables
    tables = []
    for src, kind in data_srcs:
        path = _g(src, "path")
        source_id = _g(src, "source_id")
        stem = os.path.splitext(os.path.basename(path))[0]
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in m["tab"].list_sheets(path):
                    t = m["tab"].read_table(path, sheet)
                    tables.append({
                        "name": _g(t, "name"), "columns": list(_g(t, "columns")),
                        "rows": _g(t, "rows"), "lines": _g(t, "lines"),
                        "pointers": None, "sheet": sheet, "kind": "excel",
                        "source_id": source_id,
                    })
            else:
                t = m["tab"].read_table(path)
                tables.append({
                    "name": _g(t, "name"), "columns": list(_g(t, "columns")),
                    "rows": _g(t, "rows"), "lines": _g(t, "lines"),
                    "pointers": None, "sheet": None, "kind": "delimited",
                    "source_id": source_id,
                })
        else:
            if kind == "tree":
                flat = m["trf"].flatten(m["trr"].read_tree(path), stem)
            else:
                flat = m["trf"].flatten(_g(m["lgr"].read_log(path), "records"), stem)
            for idx, ft in enumerate(flat):
                tables.append({
                    "name": _g(ft, "name"), "columns": list(_g(ft, "columns")),
                    "rows": _g(ft, "rows"), "lines": None,
                    "pointers": _g(ft, "pointers"), "sheet": None,
                    "kind": "log" if kind == "log" and idx == 0 else "pointer",
                    "source_id": source_id,
                })

    # 4-5. Profiles and table model
    table_model = None
    profiles = []
    if data_srcs:
        seen = set()
        rows_by_table = {}
        for t in tables:
            prof = tp.profile_table(t["name"], t["source_id"], t["columns"], t["rows"])
            name = _g(prof, "name")
            if name in seen:
                k = 2
                candidate = tp.shorten_name(f"{name}_{k}")
                while candidate in seen:
                    k += 1
                    candidate = tp.shorten_name(f"{name}_{k}")
                _set(prof, "name", candidate)
                name = candidate
            seen.add(name)
            profiles.append(prof)
            rows_by_table[name] = t["rows"]
        inclusions = tp.find_relationships(profiles, rows_by_table)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # 5a. Conversations
    conv = None
    if conv_srcs:
        reserved = (
            [_g(e, "name") for e in _g(table_model, "entity_types")]
            if table_model is not None else []
        )
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conv_tables = [
            {"source_id": t["source_id"], "entity": _g(p, "name"),
             "columns": t["columns"], "rows": t["rows"]}
            for t, p in zip(tables, profiles)
        ]
        conv = cp.build_conversations(
            conv_srcs,
            model=None if _g(model_cfg, "provider") == "none" else _g(model_cfg, "extract_model"),
            cache_dir=os.path.join(run_dir, "llm"),
            max_chars=_g(extract_cfg, "chunk_chars"),
            min_confidence=_g(extract_cfg, "min_confidence"),
            reserved=reserved,
            passes=_g(extract_cfg, "passes"),
            ledger_dir=ledger_dir,
            now=now,
            tables=conv_tables,
            repo_root=repo_root,
        )

    if table_model is not None and conv is not None:
        model = _merge_models(table_model, _g(conv, "model"))
    elif table_model is not None:
        model = table_model
    else:
        model = _g(conv, "model")

    _out(
        f"Read {len(tables)} table(s) from {len(data_srcs)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )
    if conv is not None:
        line = (
            f"Read {_g(conv, 'conversations')} conversation(s) with "
            f"{_g(conv, 'messages')} message(s) from {_g(conv, 'sources')} source(s); "
            f"{_g(conv, 'facts')} fact(s) kept, {_g(conv, 'rejected')} rejected"
        )
        if _g(conv, "rejected"):
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _g(conv, "rejected_by_reason").items()
            ) + ")"
        _out(line)
        ledger = _g(conv, "ledger")
        open_n = _g(ledger, "open")
        line = f"Discrepancies: {open_n} open"
        if open_n:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _g(ledger, "open_by_kind").items()
            ) + ")"
        line += f", {_g(ledger, 'accepted')} accepted, {_g(ledger, 'resolved')} resolved"
        _out(line)
        for source_id, message in _g(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # 6. Project
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = list(_g(model, "entity_types"))
    _out(
        f"Model: {len(entity_types)} entities, "
        f"{len(list(_g(model, 'relationships')))} relationships -> {project_dir}"
    )

    # 7. Deploy
    password = urllib.parse.urlsplit(postgres_url).password
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password) if password else ""}
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _g(result, "ok"):
            _dmt_failed(result)
            return 1

    # 8. Load
    schema = "main" if target == "duckdb" else "public"
    batches = []
    if table_model is not None:
        for et, prof, t in zip(_g(table_model, "entity_types"), profiles, tables):
            batches.append(_table_batch(rl, et, prof, t))
    if conv is not None:
        batches.extend(_g(conv, "batches"))
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as e:
        _err(f"factpull: load failed: {e}")
        return 1
    for et in entity_types:
        name = _g(et, "name")
        _out(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_g(result, "stdout"))
    sys.stdout.flush()
    if not _g(result, "ok"):
        _out("Build finished with failing tests")
        _dmt_failed(result)
        return 1
    _out("Build complete")

    # 10. State
    sd.save_state(sources, state_path)
    info = {
        "config_sha256": config_sha,
        "factpull": version,
        "ledger_sha256": _ledger_hash(ledger_dir),
    }
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    return 0
