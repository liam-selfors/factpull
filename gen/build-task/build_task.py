"""The `factpull build` verb."""

import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _is_llm_error(error):
    return any(cls.__name__ == "LlmError" for cls in type(error).__mro__)


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}"
        )


def main(argv, *, repo_root="."):
    rest = list(argv[1:])
    if argv[:1] != ["build"] or not (rest == [] or (len(rest) == 2 and rest[0] == "--workspace")):
        _err(f"factpull: bad argument: {' '.join(argv)}")
        return 3
    start = rest[1] if rest else os.getcwd()

    fp_config = _load("fp-config", "fp_config", repo_root)
    source_discovery = _load("source-discovery", "source_discovery", repo_root)
    tabular_reader = _load("tabular-reader", "tabular_reader", repo_root)
    tree_reader = _load("tree-reader", "tree_reader", repo_root)
    tree_flattener = _load("tree-flattener", "tree_flattener", repo_root)
    table_profiler = _load("table-profiler", "table_profiler", repo_root)
    table_modeler = _load("table-modeler", "table_modeler", repo_root)
    conversation_pipeline = _load("conversation-pipeline", "conversation_pipeline", repo_root)
    dmt_writer = _load("dmt-writer", "dmt_writer", repo_root)
    dmt_runner = _load("dmt-runner", "dmt_runner", repo_root)
    record_loader = _load("record-loader", "record_loader", repo_root)

    mods = {
        "fp_config": fp_config,
        "source_discovery": source_discovery,
        "tabular_reader": tabular_reader,
        "tree_reader": tree_reader,
        "tree_flattener": tree_flattener,
        "table_profiler": table_profiler,
        "table_modeler": table_modeler,
        "conversation_pipeline": conversation_pipeline,
        "dmt_writer": dmt_writer,
        "dmt_runner": dmt_runner,
        "record_loader": record_loader,
    }
    try:
        return _build(start, mods, repo_root)
    except (
        fp_config.ConfigError,
        source_discovery.DiscoveryError,
        tabular_reader.TableReadError,
        tree_reader.TreeReadError,
        dmt_runner.DmtNotFound,
    ) as e:
        _err(f"factpull: {e}")
        return 3


def _build(start, m, repo_root):
    dmt_command = os.environ.get(DMT_ENV, "dmt")

    # 1. Workspace
    workspace = m["fp_config"].find_workspace(start)
    config = m["fp_config"].load_config(workspace)
    workspace = _get(config, "workspace")
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # 2. Sources
    sources = m["source_discovery"].discover(
        _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
    )
    cp = m["conversation_pipeline"]
    table_sources = []
    tree_sources = []
    conv_sources = []
    skipped = 0
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        kind = _get(source, "kind")
        ext = os.path.splitext(os.path.basename(_get(source, "path")))[1].lower()
        if kind == "table":
            table_sources.append(source)
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        elif kind == "tree" and ext in _TREE_EXTENSIONS:
            tree_sources.append(source)
        else:
            skipped += 1
    tabular_count = len(table_sources) + len(tree_sources)
    if tabular_count == 0 and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    # 3. Tables
    tables = []
    for source in sorted(table_sources + tree_sources, key=lambda s: _get(s, "source_id")):
        sid = _get(source, "source_id")
        path = _get(source, "path")
        if _get(source, "kind") == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in m["tabular_reader"].list_sheets(path):
                    t = m["tabular_reader"].read_table(path, sheet)
                    tables.append((sid, t, None, f" of sheet {sheet}"))
            else:
                t = m["tabular_reader"].read_table(path)
                tables.append((sid, t, None, ""))
        else:
            stem = os.path.splitext(os.path.basename(path))[0]
            tree = m["tree_reader"].read_tree(path)
            for ft in m["tree_flattener"].flatten(tree, stem):
                tables.append((sid, ft, _get(ft, "pointers"), ""))

    table_model = None
    profiles = []
    if tabular_count:
        # 4. Profiles
        seen = {}
        rows_by_table = {}
        for sid, t, _pointers, _suffix in tables:
            profile = m["table_profiler"].profile_table(
                _get(t, "name"), sid, _get(t, "columns"), _get(t, "rows")
            )
            base = _get(profile, "name")
            count = seen.get(base, 0) + 1
            seen[base] = count
            name = base if count == 1 else f"{base}_{count}"
            setattr(profile, "name", name)
            profiles.append(profile)
            rows_by_table[name] = _get(t, "rows")
        inclusions = m["table_profiler"].find_relationships(profiles, rows_by_table)
        # 5. Model
        table_model = m["table_modeler"].build_model(profiles, inclusions, repo_root=repo_root)

    table_entities = list(_get(table_model, "entity_types")) if table_model is not None else []
    model = table_model

    # 5a. Conversations
    conv = None
    if conv_sources:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        table_dicts = [
            {
                "source_id": sid,
                "entity": _get(profile, "name"),
                "columns": _get(t, "columns"),
                "rows": _get(t, "rows"),
            }
            for (sid, t, _p, _s), profile in zip(tables, profiles)
        ]
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=[_get(e, "name") for e in table_entities],
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=now,
                tables=table_dicts,
                repo_root=repo_root,
            )
        except Exception as e:
            if not _is_llm_error(e):
                raise
            _err(f"factpull: model call failed ({_get(e, 'category')}): {e}")
            return 1
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = type(table_model)(
                entity_types=list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types")),
                relationships=list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships")),
            )

    _out(
        f"Read {len(tables)} table(s) from {tabular_count} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )
    if conv is not None:
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
            f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
            f"{_get(conv, 'rejected')} rejected"
        )
        if _get(conv, "rejected"):
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        opened = f"{_get(ledger, 'open')} open"
        if _get(ledger, "open"):
            kinds = _get(ledger, "open_by_kind")
            opened += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        _out(
            f"Discrepancies: {opened}, {_get(ledger, 'accepted')} accepted, "
            f"{_get(ledger, 'resolved')} resolved"
        )
        for sid, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {message}")

    # 6. Project
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    m["dmt_writer"].write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    _out(
        f"Model: {len(_get(model, 'entity_types'))} entities, "
        f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
    )

    # 7. Deploy
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = m["dmt_runner"].run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _dmt_failed(args[0], result)
            return 1

    # 8. Load
    rl = m["record_loader"]
    batches = []
    for (sid, t, pointers, suffix), profile, entity in zip(tables, profiles, table_entities):
        ename = _get(entity, "name")
        fields = _get(entity, "fields")
        names = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        off = 0 if _get(profile, "primary_key") else 1
        pk_idx = [names.index(f) for f in _get(entity, "primary_key")]
        columns = _get(t, "columns")
        out_rows = []
        prov = []
        for n, row in enumerate(_get(t, "rows"), 1):
            cells = [str(n)] * off + list(row)
            out_rows.append(cells)
            key = "|".join(cells[i] for i in pk_idx)
            for i, cell in enumerate(row):
                if cell is None:
                    continue
                if pointers is not None:
                    location = f"pointer {pointers[n - 1][i]}"
                else:
                    location = f"row {n}, column {columns[i]}{suffix}"
                prov.append(
                    rl.ProvenanceRow(
                        entity=ename,
                        entity_key=key,
                        field=names[i + off],
                        source_id=sid,
                        location=location,
                        quote=cell,
                        confidence=1.0,
                    )
                )
        batches.append(rl.RowBatch(entity=ename, columns=names, types=types, rows=out_rows, provenance=prov))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as e:
        _err(f"factpull: load failed: {e}")
        return 1
    for entity in _get(model, "entity_types"):
        name = _get(entity, "name")
        _out(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    result = m["dmt_runner"].run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _dmt_failed("test", result)
        return 1
    _out("Build complete")

    # 10. State
    m["source_discovery"].save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
