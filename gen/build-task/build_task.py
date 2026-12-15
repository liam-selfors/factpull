"""The `factpull build` verb."""

import dataclasses
import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"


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
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _err(text):
    print(text, file=sys.stderr, flush=True)


def _out(text):
    print(text, flush=True)


def _is_llm_error(exc):
    return any(c.__name__ == "LlmError" for c in type(exc).__mro__)


def main(argv, *, repo_root="."):
    args = list(argv)
    rest = args[1:]
    if not (args[:1] == ["build"] and (rest == [] or (len(rest) == 2 and rest[0] == "--workspace"))):
        _err(f"factpull: bad arguments: {' '.join(args)}")
        return 3
    start = rest[1] if rest else os.getcwd()

    mods = {
        "cfg": _load("fp-config", repo_root),
        "sd": _load("source-discovery", repo_root),
        "cp": _load("conversation-pipeline", repo_root),
        "tr": _load("tabular-reader", repo_root),
        "tp": _load("table-profiler", repo_root),
        "tm": _load("table-modeler", repo_root),
        "dw": _load("dmt-writer", repo_root),
        "dr": _load("dmt-runner", repo_root),
        "rl": _load("record-loader", repo_root),
    }
    try:
        return _build(start, repo_root, mods)
    except (mods["cfg"].ConfigError, mods["sd"].DiscoveryError,
            mods["tr"].TableReadError, mods["dr"].DmtNotFound) as exc:
        _err(f"factpull: {exc}")
        return 3


def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
             f"{_get(d, 'code')}: {_get(d, 'message')}")


def _build(start, repo_root, m):
    cfg, sd, cp, tr, tp, tm, dw, dr, rl = (
        m["cfg"], m["sd"], m["cp"], m["tr"], m["tp"], m["tm"], m["dw"], m["dr"], m["rl"])

    # Step 1
    workspace = cfg.find_workspace(start)
    config = cfg.load_config(workspace)
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # Step 2
    sources = sd.discover(_get(sources_cfg, "paths"), _get(sources_cfg, "exclude"),
                          workspace, repo_root=repo_root)
    table_sources = []
    conv_sources = []
    other = []
    for source in sources:
        if _get(source, "kind") == "table":
            table_sources.append(source)
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        else:
            other.append(source)
    if not table_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    reads = []  # (source, sheet, table, profile)
    table_model = None
    if table_sources:
        # Step 3
        for source in sorted(table_sources, key=lambda s: _get(s, "source_id")):
            path = _get(source, "path")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tr.list_sheets(path):
                    reads.append([source, sheet, tr.read_table(path, sheet)])
            else:
                reads.append([source, None, tr.read_table(path)])

        # Step 4
        seen = set()
        profiles = []
        rows_by_table = {}
        for item in reads:
            source, _sheet, table = item
            profile = tp.profile_table(_get(table, "name"), _get(source, "source_id"),
                                       _get(table, "columns"), _get(table, "rows"))
            name = _get(profile, "name")
            if name in seen:
                n = 2
                while f"{name}_{n}" in seen:
                    n += 1
                name = f"{name}_{n}"
                profile = dataclasses.replace(profile, name=name)
            seen.add(name)
            profiles.append(profile)
            item.append(profile)
            rows_by_table[name] = _get(table, "rows")
        inclusions = tp.find_relationships(profiles, rows_by_table)

        # Step 5
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    model = table_model
    conv = None
    if conv_sources:
        # Step 5a
        reserved = []
        if table_model is not None:
            reserved = [_get(e, "name") for e in _get(table_model, "entity_types")]
        tables = [{"source_id": _get(source, "source_id"), "entity": _get(profile, "name"),
                   "columns": _get(table, "columns"), "rows": _get(table, "rows")}
                  for source, _sheet, table, profile in reads]
        extract_model = None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=extract_model,
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=now,
                tables=tables,
                repo_root=repo_root,
            )
        except Exception as exc:
            if not _is_llm_error(exc):
                raise
            _err(f"factpull: model call failed ({_get(exc, 'category')}): {exc}")
            return 1
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = type(table_model)(
                entity_types=list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types")),
                relationships=list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships")),
            )

    _out(f"Read {len(reads)} table(s) from {len(table_sources)} source(s); "
         f"skipped {len(other)} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected != 0:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        line = f"Discrepancies: {opened} open"
        if opened != 0:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        _out(line)
        for sid, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {message}")

    # Step 6
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    _out(f"Model: {len(_get(model, 'entity_types'))} entities, "
         f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # Step 7
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for cmd_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dr.run_dmt(project_dir, cmd_args, dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _report_dmt_failure(cmd_args[0], result)
            return 1

    # Step 8
    batches = []
    if table_model is not None:
        for entity, (source, sheet, table, profile) in zip(_get(table_model, "entity_types"), reads):
            batches.append(_table_batch(rl, entity, source, sheet, table, profile))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as exc:
        _err(f"factpull: load failed: {exc}")
        return 1
    for entity in _get(model, "entity_types"):
        name = _get(entity, "name")
        _out(f"Loaded {_get(counts, name)} rows into {name}")

    # Step 9
    result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    # Step 10
    sd.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    _out("Build complete")
    return 0


def _table_batch(rl, entity, source, sheet, table, profile):
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    pk_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    source_id = _get(source, "source_id")
    source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    rows = []
    provenance = []
    for i, cells in enumerate(_get(table, "rows"), 1):
        row = ([str(i)] if surrogate else []) + list(cells)
        rows.append(row)
        key = "|".join(row[j] for j in pk_idx)
        for j, cell in enumerate(cells):
            if cell is None:
                continue
            provenance.append(rl.ProvenanceRow(
                entity=name,
                entity_key=key,
                field=columns[j + offset],
                source_id=source_id,
                location=f"row {i}, column {source_names[j]}{suffix}",
                quote=cell,
                confidence=1.0,
            ))
    return rl.RowBatch(entity=name, columns=columns, types=types, rows=rows, provenance=provenance)
