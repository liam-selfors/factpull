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

VALUE_KINDS = ("value_conflict", "superseded", "low_support")

KIND_ORDER = {
    "unstable": 0,
    "value_conflict": 1,
    "superseded": 2,
    "low_support": 3,
    "dropped": 4,
    "contradiction": 5,
    "cross_source": 6,
}

USAGE = {
    "discrepancies": "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n",
    "resolve": "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] [--actor ACTOR] [--workspace DIR]\n",
}

FLAGS = {
    "discrepancies": ({"--json", "--all"}, {"--kind", "--workspace"}),
    "resolve": ({"--accept", "--reopen"}, {"--value", "--note", "--actor", "--workspace"}),
}

EVIDENCE_KEYS = ("observation_id", "source_id", "message_id", "location", "quote", "confidence")


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        root = _tool_root()
        if root is not None:
            d = os.path.join(root, "gen", slug)
    path = os.path.abspath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == os.path.realpath(path):
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def event_id(discrepancy_id, action, at):
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _err(message, code):
    sys.stderr.write("factpull: " + message + "\n")
    return code


def _flat(exc):
    return re.sub(r"\s*\n\s*", " ", str(exc)).strip()


def _parse(verb, args):
    flags, valued = FLAGS[verb]
    opts = {}
    positional = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in flags or a in valued:
            if a in opts:
                return None
            if a in valued:
                if i + 1 >= len(args):
                    return None
                opts[a] = args[i + 1]
                i += 2
            else:
                opts[a] = True
                i += 1
        elif a.startswith("-"):
            return None
        else:
            positional.append(a)
            i += 1
    if verb == "discrepancies":
        if positional:
            return None
    else:
        if len(positional) != 1:
            return None
        if sum(1 for k in ("--value", "--accept", "--reopen") if k in opts) != 1:
            return None
        opts["ID"] = positional[0]
    return opts


def _rows(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    opts = _parse(verb, argv[1:])
    if opts is None:
        sys.stderr.write(USAGE[verb])
        return 3

    fp_config = _load("fp-config", repo_root)
    try:
        workspace = fp_config.find_workspace(opts.get("--workspace", "."))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as e:
        return _err(str(e), 3)

    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _err("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _err("no database at %s; run factpull build first" % path, 1)

    fact_ledger = _load("fact-ledger", repo_root)
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    try:
        with duckdb.connect(path, read_only=True) as con:
            found = con.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_catalog = current_database() AND table_schema = 'main' "
                "AND table_name = 'discrepancy'"
            ).fetchone()[0]
            if not found:
                return _err(
                    "no discrepancies in %s; build with conversation or document sources first" % path, 1
                )
            disc_rows = _rows(con, "SELECT * FROM main.discrepancy")
            claims = {c["claim_key"]: c for c in _rows(con, "SELECT * FROM main.claim")}
            if verb == "resolve":
                return _resolve(opts, disc_rows, claims, fact_ledger, ledger_dir, now)
            evidence_rows = _rows(
                con,
                "SELECT dob.discrepancy_id, o.observation_id, o.source_id, o.message_id, "
                "o.location, o.quote, o.confidence "
                "FROM main.discrepancy_observation dob "
                "JOIN main.observation o ON o.observation_id = dob.observation_id "
                "ORDER BY o.observation_id",
            )
            events = _get(fact_ledger.read(ledger_dir), "events")
    except duckdb.Error as e:
        return _err(_flat(e), 1)
    except fact_ledger.LedgerError as e:
        return _err(_flat(e), 1)

    return _list(opts, disc_rows, claims, evidence_rows, events)


def _list(opts, disc_rows, claims, evidence_rows, events):
    last_action = {}
    for ev in events:
        last_action[_get(ev, "discrepancy_id")] = _get(ev, "action")

    evidence = {}
    for e in evidence_rows:
        item = {k: e[k] for k in EVIDENCE_KEYS}
        item["confidence"] = float(item["confidence"])
        evidence.setdefault(e["discrepancy_id"], []).append(item)

    listed = []
    for row in disc_rows:
        merged = {**claims.get(row["claim_key"], {}), **row}
        did = row["discrepancy_id"]
        if did in last_action:
            merged["status"] = STATUS_BY_ACTION[last_action[did]]
        if "--all" not in opts and merged["status"] != "open":
            continue
        if "--kind" in opts and merged["kind"] != opts["--kind"]:
            continue
        listed.append(merged)
    listed.sort(key=lambda r: (KIND_ORDER[r["kind"]], r["discrepancy_id"]))

    if "--json" in opts:
        items = []
        for r in listed:
            opened = r.get("opened_at")
            items.append({
                "discrepancy_id": r["discrepancy_id"],
                "kind": r["kind"],
                "status": r["status"],
                "claim_key": r["claim_key"],
                "entity_type": r.get("entity_type"),
                "entity_name": r.get("entity_name"),
                "subject": r.get("subject"),
                "target_name": r.get("target_name"),
                "current_value": r.get("current_value"),
                "values": r["observed_values"].split(" / "),
                "source_ids": r["source_ids"].split(", "),
                "suggested_check": r.get("suggested_check"),
                "opened_at": opened.isoformat() if opened is not None else None,
                "support": int(r["support"]),
                "runs": int(r["runs"]),
                "evidence": evidence.get(r["discrepancy_id"], []),
            })
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = []
    for r in listed:
        first = '%s  %s  %s  %s "%s"' % (
            r["discrepancy_id"], r["kind"], r["status"], r.get("entity_type"), r.get("entity_name"),
        )
        if r.get("subject") is not None:
            first += " %s" % r["subject"]
        lines.append(first)
        lines.append("  values: %s" % r["observed_values"])
        lines.append("  check: %s" % r.get("suggested_check"))
        for item in evidence.get(r["discrepancy_id"], []):
            where = "message %s" % item["message_id"] if item["message_id"] else item["location"]
            lines.append('  evidence: %s [%s]: "%s"' % (item["source_id"], where, item["quote"]))
    n = len(listed)
    last = "%d %s" % (n, "discrepancy" if n == 1 else "discrepancies")
    if "--all" in opts:
        last += " (all statuses)"
    lines.append(last)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _resolve(opts, disc_rows, claims, fact_ledger, ledger_dir, now):
    did = opts["ID"]
    row = next((r for r in disc_rows if r["discrepancy_id"] == did), None)
    if row is None:
        return _err("no discrepancy %s" % did, 1)

    if "--value" in opts:
        claim = claims.get(row["claim_key"])
        is_attr = claim is not None and claim.get("kind") == "attribute"
        if row["kind"] not in VALUE_KINDS or not is_attr:
            msg = (
                "--value has no effect on this %s discrepancy; "
                "use --accept to confirm it or --reopen to reopen it" % row["kind"]
            )
            if is_attr:
                other = next(
                    (r for r in disc_rows
                     if r["claim_key"] == row["claim_key"] and r["kind"] in VALUE_KINDS),
                    None,
                )
                if other is not None:
                    msg += ", or set the value on %s (%s)" % (other["discrepancy_id"], other["kind"])
            return _err(msg, 3)
        action = "resolved"
        value = opts["--value"]
    elif "--accept" in opts:
        action = "accepted"
        value = None
    else:
        action = "reopened"
        value = None

    events = _get(fact_ledger.read(ledger_dir), "events")
    fingerprint = "|".join(row["observed_values"].split(" / "))
    for ev in events:
        if _get(ev, "discrepancy_id") == did and _get(ev, "fingerprint") is not None:
            fingerprint = _get(ev, "fingerprint")

    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event = {
        "event_id": event_id(did, action, now),
        "at": now,
        "discrepancy_id": did,
        "action": action,
        "actor": opts.get("--actor", "person:cli"),
        "note": opts.get("--note"),
        "value": value,
        "fingerprint": fingerprint,
    }
    fact_ledger.append(ledger_dir, [], [], [event])
    sys.stdout.write("Recorded %s for %s. The next build applies it.\n" % (action, did))
    return 0
