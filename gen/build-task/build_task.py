"""The ``factpull build`` verb."""

import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")
_EMPTY_NOTE = "factpull: the tables are empty until the next successful build"
_REPLAN_LINE = "Emptied {n} table(s) to apply the new model: {names}"
_ROOM_LINE = (
    "Emptied {n} table(s) whose rows may not fit the new model: {names}; "
    "they stay empty until a build succeeds"
)
_CATALOG = (
    ("SELECT * FROM duckdb_tables()", "table_name", "table"),
    ("SELECT * FROM duckdb_views()", "view_name", "view"),
    ("SELECT * FROM duckdb_sequences()", "sequence_name", "sequence"),
    (
        "SELECT * FROM duckdb_functions() WHERE function_type IN ('macro', 'table_macro')",
        "function_name",
        "macro",
    ),
    ("SELECT * FROM duckdb_indexes()", "index_name", "index"),
    ("SELECT * FROM duckdb_types()", "type_name", "type"),
    ("SELECT * FROM duckdb_schemas()", None, "schema"),
)


class _Fail(Exception):
    def __init__(self, code, lines):
        super().__init__(lines[0])
        self.code = code
        self.lines = lines


# ---------------------------------------------------------------- loading


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent
    return os.path.dirname(here)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    folder = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(folder):
        folder = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(folder, name + ".py"))
    loaded = sys.modules.get(name)
    if loaded is not None and os.path.realpath(getattr(loaded, "__file__", None) or "") == path:
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- helpers


def _parse_args(argv):
    if not argv or argv[0] != "build":
        raise _Fail(3, ["factpull: usage: factpull build [--workspace DIR] [--force] [--replace]"])
    opts = {"workspace": None, "force": False, "replace": False}
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg in ("--force", "--replace"):
            opts[arg[2:]] = True
        elif arg == "--workspace" and i + 1 < len(argv):
            opts["workspace"] = argv[i + 1]
            i += 1
        else:
            raise _Fail(3, [f"factpull: unexpected argument: {arg}"])
        i += 1
    return opts


def _sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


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
        digest.update((_sha256_file(full) + "\n").encode("utf-8"))
    return digest.hexdigest()


def _read_json_object(path):
    try:
        with open(path, encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _read_build_json(path):
    doc = _read_json_object(path)
    keys = ("config_sha256", "factpull", "ledger_sha256")
    if doc is None or not all(isinstance(doc.get(key), str) for key in keys):
        return None
    return doc


def _classify(sources, pipeline):
    tablish, conversations, others = [], [], 0
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        kind = _get(source, "kind")
        if kind in ("table", "log"):
            tablish.append(source)
        elif pipeline.is_conversation_source(source):
            conversations.append(source)
        elif kind == "tree" and os.path.splitext(_get(source, "path"))[1].lower() in _TREE_EXTENSIONS:
            tablish.append(source)
        else:
            others += 1
    return tablish, conversations, others


def _model_tables(project_dir):
    import yaml

    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
    except (OSError, ValueError, yaml.YAMLError):
        return set()
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(entities, list):
        return set()
    return {(e.get("schema"), e.get("name")) for e in entities if isinstance(e, dict)}


def _other_objects(duckdb_path, project_dir):
    import duckdb

    own = _model_tables(project_dir)
    own.add(("main", "factpull_provenance"))
    found = set()
    connection = duckdb.connect(duckdb_path, read_only=True)
    try:
        database = connection.execute("SELECT current_database()").fetchone()[0]
        for query, name_column, kind in _CATALOG:
            cursor = connection.execute(query)
            columns = [d[0] for d in cursor.description]
            for values in cursor.fetchall():
                row = dict(zip(columns, values))
                if row["database_name"] != database or row.get("internal"):
                    continue
                schema = row["schema_name"]
                if name_column is None:
                    if schema != "main":
                        found.add(f"{schema} (schema)")
                    continue
                name = row[name_column]
                if kind == "table" and (
                    (schema, name) in own or (schema == "main" and name.startswith("dmt_"))
                ):
                    continue
                found.add(f"{schema}.{name} ({kind})")
    finally:
        connection.close()
    return sorted(found)


def _table(obj, source_id, kind, **extra):
    table = {
        "name": _get(obj, "name"),
        "columns": _get(obj, "columns"),
        "rows": _get(obj, "rows"),
        "source_id": source_id,
        "kind": kind,
    }
    table.update(extra)
    return table


def _profiles(profiler, tables):
    profiles, used = [], set()
    for table in tables:
        profile = profiler.profile_table(table["name"], table["source_id"], table["columns"], table["rows"])
        name = _get(profile, "name")
        if name in used:
            n = 2
            while profiler.shorten_name(f"{name}_{n}") in used:
                n += 1
            name = profiler.shorten_name(f"{name}_{n}")
            if isinstance(profile, dict):
                profile["name"] = name
            else:
                profile.name = name
        used.add(name)
        profiles.append(profile)
    return profiles


def _pointer_location(pointer):
    return "document root" if pointer == "" else f"pointer {pointer}"


def _plain_quote(_r, _c, cell):
    return cell


def _locator(table):
    names = table["columns"]
    kind = table["kind"]
    if kind == "delimited":
        lines = table["lines"]
        return (lambda r, c: f"line {lines[r]}, column {names[c]}"), _plain_quote
    if kind == "excel":
        lines = table["lines"]
        sheet = table["sheet"]
        return (lambda r, c: f"row {lines[r]}, column {names[c]} of sheet {sheet}"), _plain_quote
    if kind == "log":
        rows = table["rows"]
        written = table["written"]
        index = names.index("log_line")
        return (
            (lambda r, c: f"line {rows[r][index]}, field {names[c]}"),
            (lambda r, c, cell: written[r].get(names[c], cell)),
        )
    pointers = table["pointers"]
    return (lambda r, c: _pointer_location(pointers[r][c])), _plain_quote


def _provenance(row_class, entity, fields, offset, key_index, rows, table):
    locate, quote = _locator(table)
    source_id = table["source_id"]
    for r, row in enumerate(rows):
        key = "|".join(row[j] for j in key_index)
        for c in range(offset, len(row)):
            cell = row[c]
            if cell is not None:
                yield row_class(
                    entity=entity,
                    entity_key=key,
                    field=fields[c],
                    source_id=source_id,
                    location=locate(r, c - offset),
                    quote=quote(r, c - offset, cell),
                    confidence=1.0,
                )


def _table_batches(loader, model, profiles, tables):
    batches = []
    for entity, profile, table in zip(_get(model, "entity_types"), profiles, tables):
        name = _get(entity, "name")
        fields = _get(entity, "fields")
        columns = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        surrogate = not _get(profile, "primary_key")
        rows = table["rows"]
        if surrogate:
            rows = [[str(n)] + row for n, row in enumerate(rows, 1)]
        key_index = [columns.index(k) for k in _get(entity, "primary_key")]
        provenance = _provenance(
            loader.ProvenanceRow, name, columns, 1 if surrogate else 0, key_index, rows, table
        )
        batches.append(
            loader.RowBatch(entity=name, columns=columns, types=types, rows=rows, provenance=provenance)
        )
    return batches


def _entity_names(model):
    return [_get(e, "name") for e in _get(model, "entity_types")]


def _combine(parts):
    entity_types, relationships = [], []
    for part in parts:
        entity_types.extend(_get(part, "entity_types"))
        relationships.extend(_get(part, "relationships"))
    first = parts[0]
    if isinstance(first, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return type(first)(entity_types=entity_types, relationships=relationships)


def _counts(mapping):
    return ", ".join(f"{key} {value}" for key, value in mapping.items())


def _conversation_lines(built):
    rejected = _get(built, "rejected")
    read = (
        f"Read {_get(built, 'conversations')} conversation(s) with {_get(built, 'messages')} "
        f"message(s) from {_get(built, 'sources')} source(s); {_get(built, 'facts')} fact(s) kept, "
        f"{rejected} rejected"
    )
    if rejected != 0:
        read += f" ({_counts(_get(built, 'rejected_by_reason'))})"
    ledger = _get(built, "ledger")
    opened = _get(ledger, "open")
    open_text = f"{opened} open"
    if opened != 0:
        open_text += f" ({_counts(_get(ledger, 'open_by_kind'))})"
    discrepancies = (
        f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
        f"{_get(ledger, 'resolved')} resolved"
    )
    return [read, discrepancies]


def _needs_room(step):
    kind = step.get("kind")
    details = [reason.get("detail") or {} for reason in step.get("reasons") or []]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _table_of(step):
    return step.get("relation_key").partition(".")[2]


def _failure_lines(cmd, result):
    lines = [f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})"]
    diagnostics = _get(result, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            lines.append(
                f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                f"{_get(d, 'code')}: {_get(d, 'message')}"
            )
    else:
        text = _get(result, "stderr").splitlines() + _get(result, "stdout").splitlines()
        lines.extend("  " + line for line in [t for t in text if t.strip()][-20:])
    return lines


def _remove_next(path):
    for candidate in (path, path + ".wal"):
        if os.path.exists(candidate):
            os.remove(candidate)


def _backup_project(project_dir):
    if not os.path.exists(project_dir):
        return None
    copy = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
    shutil.copytree(project_dir, copy, dirs_exist_ok=True, symlinks=True)
    return copy


def _put_back(project_dir, copy):
    if os.path.exists(project_dir):
        shutil.rmtree(project_dir)
    if copy is not None:
        os.replace(copy, project_dir)


# ---------------------------------------------------------------- the build


class _Run:
    def __init__(self, repo_root, opts, config, sources, discovery, pipeline):
        self.repo_root = repo_root
        self.opts = opts
        self.config = config
        self.sources = sources
        self.discovery = discovery
        self.pipeline = pipeline
        self.workspace = _get(config, "workspace")
        output = _get(config, "output")
        self.project_dir = _get(output, "project_dir")
        self.target = _get(output, "target")
        self.duckdb_path = _get(output, "duckdb_path")
        self.postgres_url = _get(output, "postgres_url")
        self.next_path = self.duckdb_path + ".next"
        self.run_dir = os.path.join(self.workspace, ".factpull")
        self.state_path = os.path.join(self.run_dir, "state.json")
        self.build_json = os.path.join(self.run_dir, "build.json")
        self.ledger_dir = os.path.join(self.run_dir, "ledger")
        self.emptied = False
        self.phase = "deploy"
        self.copy = None
        self.env = {}

    def execute(self):
        tablish, conversations, others = _classify(self.sources, self.pipeline)
        if not tablish and not conversations:
            _err("factpull: no table or conversation sources found")
            return 1
        self.config_sha = _sha256_file(os.path.join(self.workspace, "factpull.toml"))
        self.version = _factpull_version()
        if not self.opts["force"] and self._up_to_date():
            _out("Nothing changed since the last build")
            return 0
        if self.target == "duckdb" and os.path.exists(self.duckdb_path):
            found = _other_objects(self.duckdb_path, self.project_dir)
            if found:
                listed = ", ".join(found)
                if not self.opts["replace"]:
                    _err(f"factpull: {self.duckdb_path} holds objects Factpull did not create: {listed}")
                    _err(
                        "factpull: keep your own tables and views in a separate database file that "
                        f"attaches this one read-only, ATTACH '{self.duckdb_path}' AS factpull "
                        "(READ_ONLY), or run factpull build --replace to drop them"
                    )
                    return 3
                _out(f"Replacing {len(found)} object(s) Factpull did not create: {listed}")
        self._build_model(tablish, conversations, others)
        self.copy = _backup_project(self.project_dir)
        try:
            return self._deploy()
        finally:
            if self.phase == "deploy" or (self.target == "duckdb" and self.phase == "applied"):
                if self.target == "duckdb":
                    _remove_next(self.next_path)
                _put_back(self.project_dir, self.copy)
            if self.copy is not None and os.path.exists(self.copy):
                shutil.rmtree(self.copy)

    def _up_to_date(self):
        if not (os.path.isfile(self.state_path) and os.path.isfile(self.build_json)):
            return False
        scan = self.discovery.compare(self.sources, self.state_path)
        if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
            return False
        recorded = _read_build_json(self.build_json)
        if recorded is None:
            return False
        if (
            recorded["config_sha256"] != self.config_sha
            or recorded["ledger_sha256"] != _ledger_hash(self.ledger_dir)
            or recorded["factpull"] != self.version
        ):
            return False
        return self.target != "duckdb" or os.path.exists(self.duckdb_path)

    def _read(self, tablish):
        rr = self.repo_root
        tabular = _load("tabular-reader", rr)
        trees = _load("tree-reader", rr)
        flattener = _load("tree-flattener", rr)
        logs = _load("log-reader", rr)
        errors = (tabular.TableReadError, trees.TreeReadError, logs.LogReadError)
        tables = []
        try:
            for source in tablish:
                source_id = _get(source, "source_id")
                path = _get(source, "path")
                kind = _get(source, "kind")
                stem, ext = os.path.splitext(os.path.basename(path))
                if kind == "table" and ext.lower() == ".xlsx":
                    for sheet in tabular.list_sheets(path):
                        read = tabular.read_table(path, sheet)
                        tables.append(_table(read, source_id, "excel", lines=_get(read, "lines"), sheet=sheet))
                elif kind == "table":
                    read = tabular.read_table(path)
                    tables.append(_table(read, source_id, "delimited", lines=_get(read, "lines")))
                elif kind == "tree":
                    for flat in flattener.flatten(trees.read_tree(path), stem):
                        tables.append(_table(flat, source_id, "tree", pointers=_get(flat, "pointers")))
                else:
                    log = logs.read_log(path)
                    for index, flat in enumerate(flattener.flatten(_get(log, "records"), stem)):
                        tables.append(
                            _table(
                                flat,
                                source_id,
                                "log" if index == 0 else "tree",
                                pointers=_get(flat, "pointers"),
                                written=_get(log, "written"),
                            )
                        )
        except errors as error:
            raise _Fail(3, [f"factpull: {error}"]) from error
        return tables

    def _build_model(self, tablish, conversations, others):
        rr = self.repo_root
        loader = _load("record-loader", rr)
        model_config = _get(self.config, "model")
        extract = _get(self.config, "extract")
        llm = None if _get(model_config, "provider") == "none" else _get(model_config, "extract_model")
        cache_dir = os.path.join(self.run_dir, "llm")
        parts, batches, tables, table_args, reserved = [], [], [], [], []
        if tablish:
            tables = self._read(tablish)
            profiler = _load("table-profiler", rr)
            profiles = _profiles(profiler, tables)
            rows_by_table = {_get(p, "name"): t["rows"] for p, t in zip(profiles, tables)}
            inclusions = profiler.find_relationships(profiles, rows_by_table)
            table_model = _load("table-modeler", rr).build_model(profiles, inclusions, repo_root=rr)
            parts.append(table_model)
            reserved = _entity_names(table_model)
            batches.extend(_table_batches(loader, table_model, profiles, tables))
            table_args = [
                {"source_id": t["source_id"], "entity": _get(p, "name"), "columns": t["columns"], "rows": t["rows"]}
                for p, t in zip(profiles, tables)
            ]
        lines = [
            f"Read {len(tables)} table(s) from {len(tablish)} source(s); "
            f"skipped {others} source(s) of other kinds"
        ]
        skipped = []
        if conversations:
            built = self.pipeline.build_conversations(
                conversations,
                model=llm,
                cache_dir=cache_dir,
                max_chars=_get(extract, "chunk_chars"),
                min_confidence=_get(extract, "min_confidence"),
                reserved=reserved,
                passes=_get(extract, "passes"),
                ledger_dir=self.ledger_dir,
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=table_args,
                repo_root=rr,
            )
            parts.append(_get(built, "model"))
            batches.extend(_get(built, "batches"))
            lines.extend(_conversation_lines(built))
            skipped = _get(built, "skipped")
        elif tables:
            party = _load("party-resolver", rr).resolve_parties(
                [], [], table_args, model=llm, cache_dir=cache_dir, reserved=reserved, repo_root=rr
            )
            if _get(party, "parties"):
                parts.append(_get(party, "model"))
                batches.extend(_get(party, "batches"))
        for line in lines:
            _out(line)
        for source_id, message in skipped:
            _err(f"factpull: skipped {source_id}: {message}")
        self.model = _combine(parts)
        self.batches = batches

    def _write(self, writer, db_path):
        try:
            writer.write_project(
                self.model, self.project_dir, self.target, db_path, self.postgres_url, repo_root=self.repo_root
            )
        except writer.WriteError as error:
            raise _Fail(3, [f"factpull: {error}"]) from error

    def _dmt(self, runner, args):
        try:
            return runner.run_dmt(
                self.project_dir, args, dmt_command=os.environ.get(DMT_ENV, "dmt"), env=self.env
            )
        except runner.DmtNotFound as error:
            raise _Fail(3, [f"factpull: {error}"]) from error

    def _check(self, cmd, result):
        if not _get(result, "ok"):
            raise _Fail(1, _failure_lines(cmd, result))

    def _plan_path(self):
        return os.path.join(self.project_dir, "target", "plan.json")

    def _drop_build_json(self):
        if os.path.exists(self.build_json):
            os.remove(self.build_json)

    def _empty(self, loader, changed, tables, template):
        try:
            names = list(
                loader.empty_tables(self.postgres_url, "public", changed, tables, repo_root=self.repo_root)
            )
        except loader.LoadError as error:
            raise _Fail(1, [f"factpull: load failed: {error}"]) from error
        if names:
            _out(template.format(n=len(names), names=", ".join(names)))
            self.emptied = True

    def _refused(self, names):
        doc = _read_json_object(self._plan_path())
        refusals = doc.get("refusals") if doc is not None else None
        if not isinstance(refusals, list):
            return []
        tables = []
        for item in refusals:
            key = item.get("relation_key")
            table = key[len("public."):] if isinstance(key, str) and key.startswith("public.") else None
            if item.get("code") != "E501" or table not in names:
                return []
            if table not in tables:
                tables.append(table)
        return tables

    def _make_room(self, loader, names):
        doc = _read_json_object(self._plan_path())
        steps = doc.get("steps") if doc is not None else None
        if not isinstance(steps, list):
            return
        changed = []
        for step in steps:
            if _needs_room(step):
                table = _table_of(step)
                if table not in changed:
                    changed.append(table)
        if changed:
            self._drop_build_json()
            dropped = [_table_of(step) for step in steps if step.get("kind") == "drop_table"]
            self._empty(loader, changed, names + dropped, _ROOM_LINE)

    def _swap(self, writer):
        wal = self.duckdb_path + ".wal"
        next_wal = self.next_path + ".wal"
        if os.path.exists(wal):
            os.remove(wal)
        if os.path.exists(self.next_path):
            os.replace(self.next_path, self.duckdb_path)
        if os.path.exists(next_wal):
            os.replace(next_wal, wal)
        writer.write_project(
            self.model, self.project_dir, self.target, self.duckdb_path, self.postgres_url, repo_root=self.repo_root
        )

    def _save_state(self):
        self.discovery.save_state(self.sources, self.state_path)
        doc = {
            "config_sha256": self.config_sha,
            "factpull": self.version,
            "ledger_sha256": _ledger_hash(self.ledger_dir),
        }
        with open(self.build_json, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")

    def _deploy(self):
        rr = self.repo_root
        writer = _load("dmt-writer", rr)
        runner = _load("dmt-runner", rr)
        loader = _load("record-loader", rr)
        if self.target == "duckdb":
            _remove_next(self.next_path)
            db_path = self.next_path
        else:
            db_path = self.duckdb_path
        self._write(writer, db_path)
        _out(
            f"Model: {len(_get(self.model, 'entity_types'))} entities, "
            f"{len(_get(self.model, 'relationships'))} relationships -> {self.project_dir}"
        )
        password = urllib.parse.urlsplit(self.postgres_url).password
        self.env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password or "")}
        self._check("compile", self._dmt(runner, ["compile"]))
        names = _entity_names(self.model)
        plan = self._dmt(runner, ["plan"])
        if self.target == "postgres" and _get(plan, "exit_code") == 2:
            refused = self._refused(names)
            if refused:
                self._drop_build_json()
                self._empty(loader, refused, names, _REPLAN_LINE)
                plan = self._dmt(runner, ["plan"])
        self._check("plan", plan)
        if self.target == "postgres":
            self._make_room(loader, names)
        self.phase = "applied"
        self._check("apply", self._dmt(runner, ["apply", "--allow-destructive"]))
        schema = "main" if self.target == "duckdb" else "public"
        try:
            counts = loader.load(self.target, db_path, self.postgres_url, schema, self.batches, repo_root=rr)
        except loader.LoadError as error:
            raise _Fail(1, [f"factpull: load failed: {error}"]) from error
        self.emptied = False
        for name in names:
            _out(f"Loaded {_get(counts, name)} rows into {name}")
        test = self._dmt(runner, ["test"])
        self.phase = "tested"
        stdout = _get(test, "stdout")
        if stdout:
            sys.stdout.write(stdout if stdout.endswith("\n") else stdout + "\n")
            sys.stdout.flush()
        if self.target == "duckdb":
            self._swap(writer)
        if not _get(test, "ok"):
            _out("Build finished with failing tests")
            raise _Fail(1, _failure_lines("test", test))
        self._save_state()
        _out("Build complete")
        return 0


def main(argv, *, repo_root="."):
    run = None
    try:
        opts = _parse_args(argv)
        fp_config = _load("fp-config", repo_root)
        discovery = _load("source-discovery", repo_root)
        pipeline = _load("conversation-pipeline", repo_root)
        try:
            workspace = fp_config.find_workspace(opts["workspace"] or os.getcwd())
            config = fp_config.load_config(workspace)
            sources_config = _get(config, "sources")
            sources = list(
                discovery.discover(
                    _get(sources_config, "paths"),
                    _get(sources_config, "exclude"),
                    _get(config, "workspace"),
                    repo_root=repo_root,
                )
            )
        except (fp_config.ConfigError, discovery.DiscoveryError) as error:
            raise _Fail(3, [f"factpull: {error}"]) from error
        run = _Run(repo_root, opts, config, sources, discovery, pipeline)
        return run.execute()
    except _Fail as fail:
        for line in fail.lines:
            _err(line)
        if run is not None and run.emptied:
            _err(_EMPTY_NOTE)
        return fail.code
    except Exception as error:
        if type(error).__name__ != "LlmError":
            raise
        _err(f"factpull: model call failed ({getattr(error, 'category', '')}): {error}")
        return 1
