"""The `discrepancies` and `resolve` verbs of Factpull."""

import datetime
import hashlib
import importlib.util
import json
import os
import re
import sys

import duckdb

STATUS_BY_ACTION = {
    "opened": "open",
    "reopened": "open",
    "resolved": "resolved",
    "accepted": "accepted",
    "closed": "closed",
}

_USAGE_DISCREPANCIES = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
_USAGE_RESOLVE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)

_KIND_ORDER = {
    kind: index
    for index, kind in enumerate(
        (
            "unstable",
            "value_conflict",
            "superseded",
            "low_support",
            "dropped",
            "contradiction",
            "cross_source",
        )
    )
}

_EVIDENCE_KEYS = ("observation_id", "source_id", "message_id", "location", "quote", "confidence")


def event_id(discrepancy_id, action, at):
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen":
        parent = os.path.dirname(directory)
        if parent == directory:
            return directory
        directory = parent
    return os.path.dirname(directory)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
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


def _parse(args, flags, valued):
    opts = {}
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in opts:
            return None
        if arg in flags:
            opts[arg] = True
            i += 1
        elif arg in valued and i + 1 < len(args):
            opts[arg] = args[i + 1]
            i += 2
        else:
            return None
    return opts


def _fail(message, code):
    sys.stderr.write("factpull: " + message + "\n")
    return code


def _rows(con, sql):
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _list(con, events, opts):
    claims = {row["claim_key"]: row for row in _rows(con, "SELECT * FROM main.claim")}
    status_by_id = {}
    for event in events:
        status_by_id[_get(event, "discrepancy_id")] = STATUS_BY_ACTION[_get(event, "action")]

    listed = []
    for own in _rows(con, "SELECT * FROM main.discrepancy"):
        row = {**claims.get(own["claim_key"], {}), **own}
        row["status"] = status_by_id.get(row["discrepancy_id"], row["status"])
        if "--all" not in opts and row["status"] != "open":
            continue
        if "--kind" in opts and row["kind"] != opts["--kind"]:
            continue
        listed.append(row)
    listed.sort(key=lambda r: (_KIND_ORDER.get(r["kind"], len(_KIND_ORDER)), r["discrepancy_id"]))

    evidence = {}
    for item in _rows(
        con,
        "SELECT x.discrepancy_id AS discrepancy_id, o.observation_id AS observation_id, "
        "o.source_id AS source_id, o.message_id AS message_id, o.location AS location, "
        "o.quote AS quote, o.confidence AS confidence "
        "FROM main.discrepancy_observation x "
        "JOIN main.observation o ON o.observation_id = x.observation_id "
        "ORDER BY o.observation_id",
    ):
        entry = {key: item[key] for key in _EVIDENCE_KEYS}
        entry["confidence"] = float(entry["confidence"])
        evidence.setdefault(item["discrepancy_id"], []).append(entry)

    if "--json" in opts:
        items = []
        for row in listed:
            opened_at = row.get("opened_at")
            items.append(
                {
                    "discrepancy_id": row["discrepancy_id"],
                    "kind": row["kind"],
                    "status": row["status"],
                    "claim_key": row["claim_key"],
                    "entity_type": row.get("entity_type"),
                    "entity_name": row.get("entity_name"),
                    "subject": row.get("subject"),
                    "target_name": row.get("target_name"),
                    "current_value": row.get("current_value"),
                    "values": row["observed_values"].split(" / "),
                    "source_ids": row["source_ids"].split(", "),
                    "suggested_check": row.get("suggested_check"),
                    "opened_at": None if opened_at is None else opened_at.isoformat(),
                    "support": int(row["support"]),
                    "runs": int(row["runs"]),
                    "evidence": evidence.get(row["discrepancy_id"], []),
                }
            )
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = []
    for row in listed:
        first = '%s  %s  %s  %s "%s"' % (
            row["discrepancy_id"],
            row["kind"],
            row["status"],
            row.get("entity_type"),
            row.get("entity_name"),
        )
        if row.get("subject") is not None:
            first += " %s" % row["subject"]
        lines.append(first)
        lines.append("  values: %s" % row["observed_values"])
        lines.append("  check: %s" % row.get("suggested_check"))
        for item in evidence.get(row["discrepancy_id"], []):
            if item["message_id"] is not None:
                where = "message %s" % item["message_id"]
            else:
                where = item["location"]
            lines.append('  evidence: %s [%s]: "%s"' % (item["source_id"], where, item["quote"]))
    count = len(listed)
    last = "1 discrepancy" if count == 1 else "%d discrepancies" % count
    if "--all" in opts:
        last += " (all statuses)"
    lines.append(last)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    if verb == "resolve":
        usage = _USAGE_RESOLVE
        if len(argv) < 2 or argv[1].startswith("-"):
            opts = None
        else:
            opts = _parse(
                argv[2:],
                ("--accept", "--reopen"),
                ("--value", "--note", "--actor", "--workspace"),
            )
            if opts is not None and (
                sum(1 for name in ("--value", "--accept", "--reopen") if name in opts) != 1
            ):
                opts = None
    else:
        usage = _USAGE_DISCREPANCIES
        opts = _parse(argv[1:], ("--json", "--all"), ("--kind", "--workspace"))
    if opts is None:
        sys.stderr.write(usage)
        return 3

    fp_config = _load("fp-config", repo_root)
    fact_ledger = _load("fact-ledger", repo_root)

    try:
        workspace = fp_config.find_workspace(opts.get("--workspace", os.getcwd()))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as error:
        return _fail(str(error), 3)

    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail("no database at %s; run factpull build first" % path, 1)

    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            found = con.execute(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'main' AND table_name = 'discrepancy'"
            ).fetchone()
            if found is None:
                return _fail(
                    "no discrepancies in %s; build with conversation or document sources first"
                    % path,
                    1,
                )
            if verb != "resolve":
                events = _get(fact_ledger.read(ledger_dir), "events")
                return _list(con, events, opts)
            ident = argv[1]
            row = con.execute(
                "SELECT observed_values FROM main.discrepancy WHERE discrepancy_id = ?",
                [ident],
            ).fetchone()
        finally:
            con.close()
        if row is None:
            return _fail("no discrepancy %s" % ident, 1)

        fingerprint = "|".join(row[0].split(" / "))
        for event in _get(fact_ledger.read(ledger_dir), "events"):
            if (
                _get(event, "discrepancy_id") == ident
                and _get(event, "fingerprint") is not None
            ):
                fingerprint = _get(event, "fingerprint")

        if "--value" in opts:
            action = "resolved"
        elif "--accept" in opts:
            action = "accepted"
        else:
            action = "reopened"
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        event = {
            "event_id": event_id(ident, action, now),
            "at": now,
            "discrepancy_id": ident,
            "action": action,
            "actor": opts.get("--actor", "person:cli"),
            "note": opts.get("--note"),
            "value": opts.get("--value"),
            "fingerprint": fingerprint,
        }
        fact_ledger.append(ledger_dir, [], [], [event])
    except (duckdb.Error, fact_ledger.LedgerError) as error:
        return _fail(re.sub(r"\s*\n\s*", " ", str(error)).strip(), 1)

    sys.stdout.write("Recorded %s for %s. The next build applies it.\n" % (action, ident))
    return 0
