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

KIND_ORDER = {
    k: i
    for i, k in enumerate(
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

USAGE = {
    "discrepancies": "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n",
    "resolve": "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] [--actor ACTOR] [--workspace DIR]\n",
}

FLAGS = {
    "discrepancies": (("--json", "--all"), ("--kind", "--workspace")),
    "resolve": (("--accept", "--reopen"), ("--value", "--note", "--actor", "--workspace")),
}


class _Fail(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(cur) != "gen" and os.path.dirname(cur) != cur:
        cur = os.path.dirname(cur)
    return os.path.dirname(cur)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def event_id(discrepancy_id, action, at):
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _parse(args, flags, valued):
    opts = {}
    pos = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg.startswith("-"):
            if arg in opts or (arg not in flags and arg not in valued):
                return None
            if arg in valued:
                if i + 1 >= len(args):
                    return None
                opts[arg] = args[i + 1]
                i += 2
            else:
                opts[arg] = True
                i += 1
        else:
            pos.append(arg)
            i += 1
    return opts, pos


def _clean(exc):
    return re.sub(r"\s*\n\s*", " ", str(exc)).strip()


def _rows(con, sql, params=()):
    cur = con.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _open_db(fp_config, opts):
    try:
        workspace = fp_config.find_workspace(opts.get("--workspace", os.getcwd()))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        raise _Fail(str(exc), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        raise _Fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        raise _Fail("no database at %s; run factpull build first" % path, 1)
    return workspace, path


def _check_table(con, path):
    found = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'discrepancy'"
    ).fetchone()[0]
    if not found:
        raise _Fail(
            "no discrepancies in %s; build with conversation or document sources first" % path,
            1,
        )


def _list(con, path, events, opts):
    _check_table(con, path)
    nd = len(con.execute("SELECT * FROM main.discrepancy LIMIT 0").description)
    cur = con.execute(
        "SELECT d.*, c.* FROM main.discrepancy d "
        "JOIN main.claim c ON c.claim_key = d.claim_key"
    )
    names = [d[0] for d in cur.description]
    records = []
    for row in cur.fetchall():
        rec = dict(zip(names[nd:], row[nd:]))
        rec.update(zip(names[:nd], row[:nd]))
        records.append(rec)

    evidence = {}
    for ev in _rows(
        con,
        "SELECT x.discrepancy_id AS did, o.observation_id, o.source_id, o.message_id, "
        "o.location, o.quote, o.confidence "
        "FROM main.discrepancy_observation x "
        "JOIN main.observation o ON o.observation_id = x.observation_id "
        "ORDER BY x.discrepancy_id, o.observation_id",
    ):
        evidence.setdefault(ev.pop("did"), []).append(
            {
                "observation_id": ev["observation_id"],
                "source_id": ev["source_id"],
                "message_id": ev["message_id"],
                "location": ev["location"],
                "quote": ev["quote"],
                "confidence": float(ev["confidence"]),
            }
        )

    latest = {}
    for event in events:
        latest[_get(event, "discrepancy_id")] = _get(event, "action")

    listed = []
    for rec in records:
        did = rec["discrepancy_id"]
        rec["status"] = STATUS_BY_ACTION[latest[did]] if did in latest else rec["status"]
        if "--all" not in opts and rec["status"] != "open":
            continue
        if "--kind" in opts and rec["kind"] != opts["--kind"]:
            continue
        rec["evidence"] = evidence.get(did, [])
        listed.append(rec)
    listed.sort(key=lambda r: (KIND_ORDER[r["kind"]], r["discrepancy_id"]))
    return listed


def _print_list(listed, opts):
    if "--json" in opts:
        items = []
        for r in listed:
            opened = r["opened_at"]
            items.append(
                {
                    "discrepancy_id": r["discrepancy_id"],
                    "kind": r["kind"],
                    "status": r["status"],
                    "claim_key": r["claim_key"],
                    "entity_type": r["entity_type"],
                    "entity_name": r["entity_name"],
                    "subject": r["subject"],
                    "target_name": r["target_name"],
                    "current_value": r["current_value"],
                    "values": r["observed_values"].split(" / "),
                    "source_ids": r["source_ids"].split(", "),
                    "suggested_check": r["suggested_check"],
                    "opened_at": opened.isoformat() if opened is not None else None,
                    "support": int(r["support"]),
                    "runs": int(r["runs"]),
                    "evidence": r["evidence"],
                }
            )
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return
    lines = []
    for r in listed:
        first = '%s  %s  %s  %s "%s"' % (
            r["discrepancy_id"],
            r["kind"],
            r["status"],
            r["entity_type"],
            r["entity_name"],
        )
        if r["subject"] is not None:
            first += " %s" % r["subject"]
        lines.append(first)
        lines.append("  values: %s" % r["observed_values"])
        lines.append("  check: %s" % r["suggested_check"])
        for ev in r["evidence"]:
            where = "message %s" % ev["message_id"] if ev["message_id"] else ev["location"]
            lines.append('  evidence: %s [%s]: "%s"' % (ev["source_id"], where, ev["quote"]))
    n = len(listed)
    last = "%d %s" % (n, "discrepancy" if n == 1 else "discrepancies")
    if "--all" in opts:
        last += " (all statuses)"
    lines.append(last)
    sys.stdout.write("\n".join(lines) + "\n")


def _discrepancies(opts, fp_config, fact_ledger):
    workspace, path = _open_db(fp_config, opts)
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            events = _get(fact_ledger.read(ledger_dir), "events")
            listed = _list(con, path, events, opts)
        finally:
            con.close()
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        raise _Fail(_clean(exc), 1)
    _print_list(listed, opts)
    return 0


def _resolve(opts, ident, now, fp_config, fact_ledger):
    workspace, path = _open_db(fp_config, opts)
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            _check_table(con, path)
            row = con.execute(
                "SELECT observed_values FROM main.discrepancy WHERE discrepancy_id = ?",
                [ident],
            ).fetchone()
        finally:
            con.close()
        if row is None:
            raise _Fail("no discrepancy %s" % ident, 1)
        fingerprint = "|".join(row[0].split(" / "))
        for event in _get(fact_ledger.read(ledger_dir), "events"):
            if _get(event, "discrepancy_id") == ident and _get(event, "fingerprint") is not None:
                fingerprint = _get(event, "fingerprint")
        if "--value" in opts:
            action, value = "resolved", opts["--value"]
        elif "--accept" in opts:
            action, value = "accepted", None
        else:
            action, value = "reopened", None
        at = now if now is not None else datetime.datetime.now(
            datetime.timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        event = {
            "event_id": event_id(ident, action, at),
            "at": at,
            "discrepancy_id": ident,
            "action": action,
            "actor": opts.get("--actor", "person:cli"),
            "note": opts.get("--note"),
            "value": value,
            "fingerprint": fingerprint,
        }
        fact_ledger.append(ledger_dir, [], [], [event])
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        raise _Fail(_clean(exc), 1)
    sys.stdout.write("Recorded %s for %s. The next build applies it.\n" % (action, ident))
    return 0


def main(argv, *, repo_root=".", now=None):
    verb = "resolve" if argv[0] == "resolve" else "discrepancies"
    flags, valued = FLAGS[verb]
    parsed = _parse(argv[1:], flags, valued)
    ok = parsed is not None
    if ok:
        opts, pos = parsed
        if verb == "resolve":
            chosen = sum(1 for k in ("--value", "--accept", "--reopen") if k in opts)
            ok = len(pos) == 1 and chosen == 1
        else:
            ok = not pos
    if not ok:
        sys.stderr.write(USAGE[verb])
        return 3
    fp_config = _load("fp-config", repo_root)
    fact_ledger = _load("fact-ledger", repo_root)
    try:
        if verb == "resolve":
            return _resolve(opts, pos[0], now, fp_config, fact_ledger)
        return _discrepancies(opts, fp_config, fact_ledger)
    except _Fail as fail:
        sys.stderr.write("factpull: %s\n" % fail.message)
        return fail.code
