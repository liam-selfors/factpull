"""The `factpull build` verb."""

import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tempfile

DMT_ENV = "FACTPULL_DMT"

_USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


class _Stop(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- loading


def _dep_dir(slug, repo_root):
    direct = os.path.join(repo_root, "gen", slug)
    if os.path.isdir(direct):
        return direct
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.join(os.path.dirname(here), "gen", slug)
        parent = os.path.dirname(here)
        if parent == here:
            return direct
        here = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    path = os.path.abspath(os.path.join(_dep_dir(slug, repo_root), name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- helpers


def _err(message):
    print("factpull: " + message, file=sys.stderr)


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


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
        h.update((rel + "\n").encode("utf-8"))
        h.update((_sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _version():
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
    if not isinstance(data, dict):
        return None
    for key in ("config_sha256", "ledger_sha256", "factpull"):
        if not isinstance(data.get(key), str):
            return None
    return data


def _read_plan(project_dir):
    try:
        with open(os.path.join(project_dir, "target", "plan.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _refused_tables(project_dir, entity_names):
    plan = _read_plan(project_dir)
    refusals = plan.get("refusals") if plan is not None else None
    if not isinstance(refusals, list) or not refusals:
        return []
    keys = {"public." + n: n for n in entity_names}
    out = []
    for item in refusals:
        if not isinstance(item, dict) or item.get("code") != "E501" or item.get("relation_key") not in keys:
            return []
        table = keys[item["relation_key"]]
        if table not in out:
            out.append(table)
    return out


def _needs_room(step):
    kind = step.get("kind")
    details = [(r.get("detail") or {}) for r in (step.get("reasons") or [])]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _table_of(relation_key):
    return relation_key.split(".", 1)[-1] if relation_key else None


def _is_llm_error(error):
    return any(c.__name__ == "LlmError" for c in type(error).__mro__)


def _password(url):
    from urllib.parse import unquote, urlsplit

    pw = urlsplit(url).password
    return unquote(pw) if pw else ""


def _combine(models):
    entity_types = []
    relationships = []
    for m in models:
        entity_types.extend(_get(m, "entity_types"))
        relationships.extend(_get(m, "relationships"))
    base = models[0]
    if isinstance(base, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return type(base)(entity_types=entity_types, relationships=relationships)


def _report_dmt(result, cmd):
    _err(f"dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    diagnostics = _get(result, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            sys.stderr.write(
                f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                f"{_get(d, 'code')}: {_get(d, 'message')}\n"
            )
    else:
        text = (_get(result, "stderr") or "") + "\n" + (_get(result, "stdout") or "")
        lines = [line for line in text.splitlines() if line.strip()]
        for line in lines[-20:]:
            sys.stderr.write("  " + line + "\n")


def _foreign_objects(duckdb_path, project_dir):
    import duckdb
    import yaml

    own = set()
    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        doc = None
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if isinstance(entities, list):
        for entry in entities:
            if isinstance(entry, dict):
                own.add((entry.get("schema"), entry.get("name")))

    db = "database_name = current_database()"
    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            f"SELECT schema_name, table_name FROM duckdb_tables() WHERE NOT internal AND {db}"
        ).fetchall()
        for schema, name in rows:
            if schema == "main" and (name == "factpull_provenance" or name.startswith("dmt_")):
                continue
            if (schema, name) in own:
                continue
            found.add(f"{schema}.{name} (table)")
        queries = (
            ("view", f"SELECT schema_name, view_name FROM duckdb_views() WHERE NOT internal AND {db}"),
            ("sequence", f"SELECT schema_name, sequence_name FROM duckdb_sequences() WHERE {db}"),
            ("macro", "SELECT schema_name, function_name FROM duckdb_functions() WHERE NOT internal "
                      f"AND function_type IN ('macro', 'table_macro') AND {db}"),
            ("index", f"SELECT schema_name, index_name FROM duckdb_indexes() WHERE {db}"),
            ("type", f"SELECT schema_name, type_name FROM duckdb_types() WHERE NOT internal AND {db}"),
        )
        for kind, sql in queries:
            for schema, name in con.execute(sql).fetchall():
                found.add(f"{schema}.{name} ({kind})")
        for (schema,) in con.execute(
            f"SELECT schema_name FROM duckdb_schemas() WHERE NOT internal AND {db}"
        ).fetchall():
            if schema != "main":
                found.add(f"{schema} (schema)")
    finally:
        con.close()
    return sorted(found)


# ---------------------------------------------------------------- main


def main(argv, *, repo_root="."):
    workspace_arg = None
    force = False
    replace = False
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--force":
            force = True
        elif a == "--replace":
            replace = True
        elif a == "--workspace" and i + 1 < len(args):
            workspace_arg = args[i + 1]
            i += 1
        else:
            _err(f"bad argument: {a}; {_USAGE}")
            return 3
        i += 1

    fp_config = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    ti = _load("table-ingest", repo_root)
    tm = _load("table-modeler", repo_root)
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    # Step 1: workspace.
    try:
        found_ws = fp_config.find_workspace(workspace_arg or os.getcwd())
        config = fp_config.load_config(found_ws)
    except fp_config.ConfigError as e:
        _err(str(e))
        return 3

    ws = _get(config, "workspace")
    src_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output = _get(config, "output")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    project_dir = _get(output, "project_dir")
    pg_url = _get(output, "postgres_url")
    duck = target == "duckdb"

    fp_dir = os.path.join(ws, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    ledger_dir = os.path.join(fp_dir, "ledger")
    cache_dir = os.path.join(fp_dir, "llm")

    # Step 2: sources.
    try:
        sources = sd.discover(_get(src_cfg, "paths"), _get(src_cfg, "exclude"), ws, repo_root=repo_root)
    except sd.DiscoveryError as e:
        _err(str(e))
        return 3

    tabular = []
    conv_sources = []
    skipped = 0
    for s in sources:
        kind = _get(s, "kind")
        if kind == "table":
            tabular.append(s)
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS:
            tabular.append(s)
        elif kind == "log":
            tabular.append(s)
        else:
            skipped += 1

    if not tabular and not conv_sources:
        _err("no table or conversation sources found")
        return 1

    config_sha = _sha256_file(os.path.join(ws, "factpull.toml"))
    version = _version()

    # Step 2a: up to date.
    if not force and os.path.exists(state_path) and os.path.exists(build_path):
        scan = sd.compare(sources, state_path)
        info = _read_build_json(build_path)
        if (
            not _get(scan, "new")
            and not _get(scan, "changed")
            and not _get(scan, "removed")
            and info is not None
            and info["config_sha256"] == config_sha
            and info["ledger_sha256"] == _ledger_hash(ledger_dir)
            and info["factpull"] == version
            and (not duck or os.path.exists(duckdb_path))
        ):
            print("Nothing changed since the last build")
            return 0

    # Step 2b: own database.
    if duck and os.path.isfile(duckdb_path):
        others = _foreign_objects(duckdb_path, project_dir)
        if others:
            listed = ", ".join(others)
            if not replace:
                _err(f"{duckdb_path} holds objects Factpull did not create: {listed}")
                _err(
                    "keep your own tables and views in a separate database file that attaches "
                    f"this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), "
                    "or run factpull build --replace to drop them"
                )
                return 3
            print(f"Replacing {len(others)} object(s) Factpull did not create: {listed}")

    # Steps 3 to 5: tables.
    table_set = None
    tables = []
    table_entity_types = []
    models = []
    if tabular:
        try:
            table_set = ti.read_tables(tabular, repo_root=repo_root)
        except ti.READ_ERRORS as e:
            _err(str(e))
            return 3
        tables = _get(table_set, "tables")
        table_model = tm.build_model(
            _get(table_set, "profiles"), _get(table_set, "inclusions"), repo_root=repo_root
        )
        table_entity_types = list(_get(table_model, "entity_types"))
        models.append(table_model)
    reserved = [_get(et, "name") for et in table_entity_types]

    # Step 5a / 5b.
    extra_batches = []
    conv = None
    if conv_sources:
        provider = _get(model_cfg, "provider")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if provider == "none" else _get(model_cfg, "extract_model"),
                cache_dir=cache_dir,
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=ledger_dir,
                now=now,
                tables=tables,
                repo_root=repo_root,
            )
        except Exception as e:
            if not _is_llm_error(e):
                raise
            _err(f"model call failed ({_get(e, 'category')}): {e}")
            return 1
        models.append(_get(conv, "model"))
        extra_batches = list(_get(conv, "batches"))
    elif tables:
        pr = _load("party-resolver", repo_root)
        parties = pr.resolve_parties(
            [], [], tables, model=None, cache_dir=cache_dir, reserved=reserved, repo_root=repo_root
        )
        if _get(parties, "parties"):
            models.append(_get(parties, "model"))
            extra_batches = list(_get(parties, "batches"))

    model = _combine(models)
    entity_names = [_get(et, "name") for et in _get(model, "entity_types")]

    print(
        f"Read {len(tables)} table(s) from {len(tabular)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
            f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
            f"{rejected} rejected"
        )
        if rejected:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        n_open = _get(ledger, "open")
        open_part = f"{n_open} open"
        if n_open:
            open_part += " (" + ", ".join(f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        print(
            f"Discrepancies: {open_part}, {_get(ledger, 'accepted')} accepted, "
            f"{_get(ledger, 'resolved')} resolved"
        )
        for item in _get(conv, "skipped"):
            _err(f"skipped {item[0]}: {item[1]}")

    # Steps 6 to 10.
    next_path = duckdb_path + ".next"
    db_path = next_path if duck else duckdb_path
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": _password(pg_url)}
    schema = "main" if duck else "public"

    backup = None
    if os.path.exists(project_dir):
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, dirs_exist_ok=True)

    restore = True
    emptied = False

    def run(args):
        try:
            return dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        except dr.DmtNotFound as e:
            _err(str(e))
            raise _Stop(3)

    def check(result, cmd):
        if not _get(result, "ok"):
            _report_dmt(result, cmd)
            raise _Stop(1)

    def empty(changed, names):
        try:
            return rl.empty_tables(pg_url, "public", changed, names, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"load failed: {e}")
            raise _Stop(1)

    try:
        # Step 6: project.
        if duck:
            _remove(next_path)
            _remove(next_path + ".wal")
        try:
            dw.write_project(model, project_dir, target, db_path, pg_url, repo_root=repo_root)
        except dw.WriteError as e:
            _err(str(e))
            raise _Stop(3)
        print(
            f"Model: {len(_get(model, 'entity_types'))} entities, "
            f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
        )

        # Step 7: deploy.
        check(run(["compile"]), "compile")
        plan = run(["plan"])
        if not duck and not _get(plan, "ok") and _get(plan, "exit_code") == 2:
            refused = _refused_tables(project_dir, entity_names)
            if refused:
                _remove(build_path)
                names = empty(refused, entity_names)
                if names:
                    print(f"Emptied {len(names)} table(s) to apply the new model: {', '.join(names)}")
                    emptied = True
                plan = run(["plan"])
        check(plan, "plan")

        if not duck:
            plan_doc = _read_plan(project_dir)
            steps = plan_doc.get("steps") if plan_doc is not None else None
            if not isinstance(steps, list):
                steps = []
            changed = []
            drops = []
            for step in steps:
                table = _table_of(step.get("relation_key"))
                if _needs_room(step) and table not in changed:
                    changed.append(table)
                if step.get("kind") == "drop_table":
                    drops.append(table)
            if changed:
                _remove(build_path)
                names = empty(changed, entity_names + drops)
                if names:
                    print(
                        f"Emptied {len(names)} table(s) whose rows may not fit the new model: "
                        f"{', '.join(names)}; they stay empty until a build succeeds"
                    )
                    emptied = True

        applied = run(["apply", "--allow-destructive"])
        if not duck:
            restore = False
        check(applied, "apply")

        # Step 8: load.
        batches = []
        if table_set is not None:
            batches = list(ti.table_batches(table_entity_types, table_set, repo_root=repo_root))
        batches += extra_batches
        try:
            counts = rl.load(target, db_path, pg_url, schema, batches, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"load failed: {e}")
            raise _Stop(1)
        for name in entity_names:
            print(f"Loaded {counts.get(name, 0)} rows into {name}")

        # Step 9: test.
        test = run(["test"])
        sys.stdout.write(_get(test, "stdout") or "")

        # Step 9a: swap.
        if duck:
            try:
                rl.carry_audit(duckdb_path, next_path, repo_root=repo_root)
            except rl.LoadError as e:
                _err(f"load failed: {e}")
                raise _Stop(1)
            restore = False
            _remove(duckdb_path + ".wal")
            os.replace(next_path, duckdb_path)
            if os.path.exists(next_path + ".wal"):
                os.replace(next_path + ".wal", duckdb_path + ".wal")
            dw.write_project(model, project_dir, target, duckdb_path, pg_url, repo_root=repo_root)

        if not _get(test, "ok"):
            print("Build finished with failing tests")
            _report_dmt(test, "test")
            return 1

        # Step 10: state.
        sd.save_state(sources, state_path)
        info = {"config_sha256": config_sha, "factpull": version, "ledger_sha256": _ledger_hash(ledger_dir)}
        with open(build_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
        print("Build complete")
        return 0
    except _Stop as stop:
        if restore:
            if duck:
                _remove(next_path)
                _remove(next_path + ".wal")
            if os.path.exists(project_dir):
                shutil.rmtree(project_dir)
            if backup is not None:
                os.replace(backup, project_dir)
        if emptied:
            _err("the tables are empty until the next successful build")
        return stop.code
    finally:
        if backup is not None and os.path.exists(backup):
            shutil.rmtree(backup)
