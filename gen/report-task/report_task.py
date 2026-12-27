"""The report, review and history verbs over the built DuckDB database."""

import datetime as _dt
import difflib
import importlib.util
import json
import os
import re
import sys

import duckdb

DONE = ("done", "complete", "completed", "closed", "finished", "resolved", "cancelled", "canceled")
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}

_USAGE = {
    "report": "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n",
    "review": "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n",
    "history": "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n",
}
_VALUED = {
    "report": ("--since", "--until", "--workspace"),
    "review": ("--below", "--workspace"),
    "history": ("--type", "--workspace"),
}
_REQUIRED = ("claim", "observation", "extraction_run", "discrepancy")
_UTC = _dt.timezone.utc
_MIN = _dt.datetime.min.replace(tzinfo=_UTC)


class _Usage(Exception):
    pass


class _Fail(Exception):
    pass


# ---------------------------------------------------------------- loading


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
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    mod_file = getattr(mod, "__file__", None) if mod is not None else None
    if mod_file and os.path.realpath(mod_file) == path:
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


# ---------------------------------------------------------------- helpers


def _err(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _clean(e):
    return re.sub(r"\s*\n\s*", " ", str(e)).strip()


def _date(s):
    if not isinstance(s, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s):
        return None
    try:
        return _dt.date.fromisoformat(s)
    except ValueError:
        return None


def _utc(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = _dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    if v.tzinfo is None:
        return v.replace(tzinfo=_UTC)
    return v.astimezone(_UTC)


def _said_key(o):
    return (o["said"] is None, o["said"] or _MIN, o["observation_id"])


def _evidence(o):
    return {
        "observation_id": o["observation_id"],
        "source_id": o["source_id"],
        "message_id": o["message_id"],
        "location": o["location"],
        "quote": o["quote"],
        "confidence": float(o["confidence"]),
    }


def _where(e):
    if e["message_id"] is not None:
        return f"message {e['message_id']}"
    return e["location"]


def _unique(names, norm):
    seen = set()
    out = []
    for n in names:
        k = norm(n)
        if k not in seen:
            seen.add(k)
            out.append(n)
    return out


# ---------------------------------------------------------------- arguments


def _parse(verb, args):
    valued = _VALUED[verb]
    opts = {}
    names = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in opts:
            raise _Usage()
        if a in valued:
            if i + 1 >= len(args):
                raise _Usage()
            opts[a] = args[i + 1]
            i += 2
            continue
        if a == "--json":
            opts[a] = True
        elif verb == "history" and not names and not a.startswith("-"):
            names.append(a)
        else:
            raise _Usage()
        i += 1
    if verb == "history" and not names:
        raise _Usage()
    return opts, names


def _window(opts, now):
    dates = {}
    for k in ("--since", "--until"):
        if k in opts:
            dates[k] = _date(opts[k])
            if dates[k] is None:
                raise _Usage()
    s = dates.get("--since")
    u = dates.get("--until")
    week = _dt.timedelta(days=6)
    if s is None and u is None:
        if now is None:
            u = _dt.datetime.now(_UTC).date()
        else:
            u = _dt.date.fromisoformat(now[:10])
        s = u - week
    elif u is None:
        u = s + week
    elif s is None:
        s = u - week
    if s > u:
        raise _Usage()
    return s, u


def _below(opts):
    if "--below" not in opts:
        return 0.7
    try:
        x = float(opts["--below"])
    except ValueError:
        raise _Usage()
    if not 0 < x <= 1:
        raise _Usage()
    return x


# ---------------------------------------------------------------- database


def _tables(con):
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_catalog = current_database() AND table_schema = 'main'"
    ).fetchall()
    return {r[0] for r in rows}


def _columns(con, table):
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_catalog = current_database() AND table_schema = 'main' AND table_name = ?",
        [table],
    ).fetchall()
    return {r[0] for r in rows}


def _rows(con, table, cols, tail=""):
    sql = f"SELECT {', '.join(cols)} FROM main.{table}{tail}"
    return [dict(zip(cols, r)) for r in con.execute(sql).fetchall()]


def _load_data(con, tables, norm, history):
    run_cols = ["run_id", "source_id", "started_at", "content_hash", "model_name", "prompt_version"]
    if "kind" in _columns(con, "extraction_run"):
        run_cols.append("kind")
    runs = _rows(con, "extraction_run", run_cols)
    latest = {}
    for r in runs:
        if r.get("kind") == "correction":
            continue
        cur = latest.get(r["source_id"])
        if cur is None or (r["started_at"], r["run_id"]) > (cur["started_at"], cur["run_id"]):
            latest[r["source_id"]] = r
    current = set()
    for r in runs:
        lat = latest.get(r["source_id"])
        if lat is None:
            continue
        if r.get("kind") == "correction":
            ok = r["content_hash"] == lat["content_hash"]
        else:
            ok = (r["content_hash"], r["model_name"], r["prompt_version"]) == (
                lat["content_hash"], lat["model_name"], lat["prompt_version"])
        if ok:
            current.add(r["run_id"])

    obs_cols = ["observation_id", "run_id", "claim_key", "source_id", "message_id", "location", "quote", "confidence"]
    if history:
        obs_cols += ["value", "target_name"]
        ocols = _columns(con, "observation")
        if "stated_value" in ocols and "correction_id" in ocols:
            obs_cols += ["stated_value", "correction_id"]
    observations = _rows(con, "observation", obs_cols)

    messages = _rows(con, "message", ["message_id", "conversation_id", "sent_at"]) if "message" in tables else []
    convs = _rows(con, "conversation", ["conversation_id", "started_at"]) if "conversation" in tables else []
    msg = {m["message_id"]: m for m in messages}
    conv = {c["conversation_id"]: c["started_at"] for c in convs}
    said_cache = {}

    def said(mid):
        if mid not in said_cache:
            m = msg.get(mid)
            t = None
            if m is not None:
                t = m["sent_at"] if m["sent_at"] is not None else conv.get(m["conversation_id"])
            said_cache[mid] = _utc(t)
        return said_cache[mid]

    cur_by_key = {}
    all_by_key = {}
    for o in observations:
        o["said"] = said(o["message_id"])
        o["current"] = o["run_id"] in current
        all_by_key.setdefault(o["claim_key"], []).append(o)
        if o["current"]:
            cur_by_key.setdefault(o["claim_key"], []).append(o)

    claims = _rows(
        con, "claim",
        ["claim_key", "kind", "entity_type", "entity_name", "subject", "target_name", "current_value", "first_seen"],
        " WHERE support > 0 ORDER BY rowid",
    )
    groups = {}
    order = []
    for c in claims:
        c["_nt"] = norm(c["entity_type"])
        c["_nn"] = norm(c["entity_name"])
        c["_ns"] = norm(c["subject"])
        p = (c["_nt"], c["_nn"])
        g = groups.get(p)
        if g is None:
            g = groups[p] = []
            order.append(p)
        g.append(c)

    entities = []
    for p in order:
        g = groups[p]
        ent = next((c for c in g if c["kind"] == "entity"), None)
        if ent is not None:
            e = {
                "claim_key": ent["claim_key"],
                "entity_type": ent["entity_type"],
                "entity_name": ent["entity_name"],
                "obs": cur_by_key.get(ent["claim_key"], []),
                "first_seen": _utc(ent["first_seen"]),
            }
        else:
            e = {
                "claim_key": f"entity|{p[0]}|{p[1]}",
                "entity_type": g[0]["entity_type"],
                "entity_name": g[0]["entity_name"],
                "obs": [o for c in g for o in cur_by_key.get(c["claim_key"], [])],
                "first_seen": min(_utc(c["first_seen"]) for c in g),
            }
        e["entity_claim"] = ent
        e["nt"], e["nn"] = p
        e["claims"] = [c for c in g if c["kind"] in ("attribute", "relationship")]
        e["keys"] = {c["claim_key"] for c in g}
        saids = [o["said"] for o in e["obs"] if o["said"] is not None]
        if saids:
            e["date"] = min(saids).date().isoformat()
            e["date_source"] = "said"
        else:
            e["date"] = e["first_seen"].date().isoformat()
            e["date_source"] = "first_read"
        entities.append(e)

    return {
        "claims": claims,
        "cur_by_key": cur_by_key,
        "all_by_key": all_by_key,
        "entities": entities,
    }


def _open_lookup(con, ledger):
    last = {}
    for ev in _get(ledger, "events"):
        last[_get(ev, "discrepancy_id")] = STATUS_BY_ACTION[_get(ev, "action")]
    open_by_key = {}
    for d in _rows(con, "discrepancy", ["discrepancy_id", "claim_key", "status"]):
        if last.get(d["discrepancy_id"], d["status"]) == "open":
            open_by_key.setdefault(d["claim_key"], []).append(d["discrepancy_id"])

    def open_for(e):
        return sorted(i for k in e["keys"] for i in open_by_key.get(k, []))

    return open_for


# ---------------------------------------------------------------- report


def _tail_lines(ev, wordings, od):
    out = []
    if ev:
        e = ev[0]
        out.append(f'    "{e["quote"]}" {e["source_id"]} [{_where(e)}]')
    if wordings:
        out.append("    also worded as: " + ", ".join(f'"{w}"' for w in wordings))
    if od:
        out.append("    open discrepancies: " + ", ".join(od))
    return out


def _report(con, tables, data, norm, open_for, since_d, until_d, as_json):
    since = since_d.isoformat()
    until = until_d.isoformat()
    cv_by_key = {}
    if "claim_value" in tables:
        for r in _rows(con, "claim_value", ["claim_key", "value", "first_seen"]):
            cv_by_key.setdefault(r["claim_key"], []).append(r)

    def wordings_of(e):
        c = e["entity_claim"]
        if c is None:
            return []
        rows = [r for r in cv_by_key.get(c["claim_key"], []) if norm(r["value"]) != c["_nn"]]
        rows.sort(key=lambda r: (r["first_seen"], r["value"]))
        return [r["value"] for r in rows]

    def first_attr(e, subj):
        return next((c["current_value"] for c in e["claims"]
                     if c["kind"] == "attribute" and c["_ns"] == subj), None)

    def targets(e, subj):
        return _unique([c["target_name"] for c in e["claims"]
                        if c["kind"] == "relationship" and c["_ns"] == subj], norm)

    retired = {norm(c["target_name"]) for c in data["claims"]
               if c["kind"] == "relationship" and c["_nt"] == "decision" and c["_ns"] == "supersedes"}

    decisions = []
    items = []
    for e in data["entities"]:
        if e["nt"] == "decision":
            if e["nn"] in retired or not since <= e["date"] <= until:
                continue
            d = {
                "claim_key": e["claim_key"],
                "name": e["entity_name"],
                "date": e["date"],
                "date_source": e["date_source"],
                "attributes": [{"name": c["subject"], "value": c["current_value"]}
                               for c in e["claims"] if c["kind"] == "attribute"],
                "decided_by": targets(e, "decided_by"),
                "open_discrepancies": open_for(e),
                "evidence": [_evidence(o) for o in sorted(e["obs"], key=_said_key)],
                "also_worded_as": wordings_of(e),
            }
            decisions.append(((e["date"], e["nn"], e["claim_key"]), d))
        elif e["nt"] == "action_item":
            if e["date"] > until:
                continue
            status = first_attr(e, "status")
            if norm(status) in DONE:
                continue
            owners = targets(e, "owned_by")
            owner = ", ".join(owners) if owners else first_attr(e, "owner")
            due = first_attr(e, "due_date")
            due_d = _date(due)
            overdue = due_d is not None and due_d < until_d
            group = 0 if overdue else (1 if due_d is not None else 2)
            key = (group, due_d if group < 2 else e["date"], e["nn"], e["claim_key"])
            it = {
                "claim_key": e["claim_key"],
                "name": e["entity_name"],
                "date": e["date"],
                "date_source": e["date_source"],
                "owner": owner,
                "due": due,
                "status": status,
                "overdue": overdue,
                "new": since <= e["date"] <= until,
                "open_discrepancies": open_for(e),
                "evidence": [_evidence(o) for o in sorted(e["obs"], key=_said_key)],
                "also_worded_as": wordings_of(e),
            }
            items.append((key, it))
    decisions = [d for _, d in sorted(decisions, key=lambda t: t[0])]
    items = [i for _, i in sorted(items, key=lambda t: t[0])]

    if as_json:
        report = {"since": since, "until": until, "decisions": decisions, "action_items": items}
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"

    out = [f"Decisions and open action items, {since} to {until}", "", f"Decisions ({len(decisions)})"]
    if not decisions:
        out.append("- none")
    for d in decisions:
        line = f"- {d['date']}"
        if d["date_source"] == "first_read":
            line += " (first read)"
        line += f"  {d['name']}"
        if d["attributes"]:
            line += " (" + "; ".join(f"{a['name']}: {a['value']}" for a in d["attributes"]) + ")"
        if d["decided_by"]:
            line += ", decided by " + ", ".join(d["decided_by"])
        out.append(line)
        out.extend(_tail_lines(d["evidence"], d["also_worded_as"], d["open_discrepancies"]))
    out.append("")
    k = sum(1 for i in items if i["overdue"])
    out.append(f"Open action items ({len(items)}" + (f", {k} overdue" if k else "") + ")")
    if not items:
        out.append("- none")
    for i in items:
        owner = "-" if i["owner"] is None else i["owner"]
        due = "-" if i["due"] is None else i["due"]
        line = f"- {i['name']}  owner: {owner}  due: {due}"
        if i["status"] is not None:
            line += f"  status: {i['status']}"
        if i["overdue"]:
            line += "  OVERDUE"
        if i["new"]:
            line += "  NEW"
        out.append(line)
        out.extend(_tail_lines(i["evidence"], i["also_worded_as"], i["open_discrepancies"]))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- review


def _review(data, below, as_json):
    listed = []
    for c in data["claims"]:
        obs = data["cur_by_key"].get(c["claim_key"])
        if not obs:
            continue
        conf = max(float(o["confidence"]) for o in obs)
        if conf < below:
            listed.append((conf, c["claim_key"], c, obs))
    listed.sort(key=lambda t: (t[0], t[1]))

    items = []
    for conf, _, c, obs in listed:
        ev = [_evidence(o) for o in sorted(obs, key=lambda o: (-float(o["confidence"]), o["observation_id"]))]
        items.append({
            "claim_key": c["claim_key"],
            "kind": c["kind"],
            "entity_type": c["entity_type"],
            "entity_name": c["entity_name"],
            "subject": c["subject"],
            "target_name": c["target_name"],
            "current_value": c["current_value"],
            "confidence": conf,
            "evidence": ev,
        })

    if as_json:
        return json.dumps(items, ensure_ascii=False, indent=2) + "\n"

    out = []
    for it in items:
        line = (f"{it['claim_key']}  {format(it['confidence'], '.2f')}  {it['kind']}  "
                f"{it['entity_type']} \"{it['entity_name']}\"")
        if it["subject"] is not None:
            line += f" {it['subject']}"
        if it["target_name"] is not None:
            line += f" -> \"{it['target_name']}\""
        if it["kind"] == "attribute":
            line += f" = {it['current_value']}"
        out.append(line)
        for e in it["evidence"]:
            out.append(f"  evidence: {e['source_id']} [{_where(e)}] {format(e['confidence'], '.2f')}: \"{e['quote']}\"")
    n = len(items)
    out.append(f"{n} claim{'' if n == 1 else 's'} to review (best confidence below {format(below, 'g')})")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- history


def _history(data, norm, open_for, name, type_, as_json):
    nname = norm(name)
    pool = [e for e in data["entities"] if type_ is None or e["nt"] == norm(type_)]
    found = [e for e in pool if e["nn"] == nname]
    if not found:
        first = {}
        for e in pool:
            first.setdefault(e["nn"], e["entity_name"])
        close = difflib.get_close_matches(nname, sorted(first), n=5, cutoff=0.6)
        message = f"no entity named {name}"
        if close:
            message += "; closest: " + ", ".join(first[n] for n in close)
        raise _Fail(message)

    items = []
    for e in found:
        replaced_by = _unique([c["entity_name"] for c in data["claims"]
                               if c["kind"] == "relationship" and c["_ns"] == "supersedes"
                               and c["_nt"] == e["nt"] and norm(c["target_name"]) == e["nn"]], norm)
        claims = []
        for c in e["claims"]:
            entries = []
            seen = {}
            for o in sorted(data["all_by_key"].get(c["claim_key"], []), key=_said_key):
                value = o["value"] if c["kind"] == "attribute" else o["target_name"]
                k = (value, o["source_id"], o["message_id"], o["location"])
                if k in seen:
                    seen[k]["current"] = seen[k]["current"] or o["current"]
                    continue
                entry = {
                    "value": value,
                    "source_id": o["source_id"],
                    "message_id": o["message_id"],
                    "location": o["location"],
                    "quote": o["quote"],
                    "said": o["said"].strftime("%Y-%m-%dT%H:%M:%SZ") if o["said"] is not None else None,
                    "current": o["current"],
                    "stated": o.get("stated_value") if o.get("correction_id") is not None else None,
                }
                seen[k] = entry
                entries.append(entry)
            claims.append({
                "claim_key": c["claim_key"],
                "kind": c["kind"],
                "subject": c["subject"],
                "target_name": c["target_name"],
                "current_value": c["current_value"],
                "timeline": entries,
            })
        items.append({
            "claim_key": e["claim_key"],
            "entity_type": e["entity_type"],
            "name": e["entity_name"],
            "date": e["date"],
            "date_source": e["date_source"],
            "replaced_by": replaced_by,
            "open_discrepancies": open_for(e),
            "claims": claims,
        })

    if as_json:
        return json.dumps(items, ensure_ascii=False, indent=2) + "\n"

    out = []
    for n, it in enumerate(items):
        if n:
            out.append("")
        head = f"{it['entity_type']} \"{it['name']}\"  {it['date']}"
        if it["date_source"] == "first_read":
            head += " (first read)"
        if it["replaced_by"]:
            head += "  replaced by " + ", ".join(it["replaced_by"])
        out.append(head)
        if it["open_discrepancies"]:
            out.append("  open discrepancies: " + ", ".join(it["open_discrepancies"]))
        for c in it["claims"]:
            if c["kind"] == "attribute":
                out.append(f"  {c['subject']}: {c['current_value']}")
            else:
                out.append(f"  {c['subject']} -> \"{c['target_name']}\"")
            for en in c["timeline"]:
                said = "undated" if en["said"] is None else en["said"][:10] + " " + en["said"][11:16]
                value = "-" if en["value"] is None else str(en["value"])
                if en["stated"] is not None:
                    value += f" (corrected; stated {en['stated']})"
                line = f"    {said}  {value}  {en['source_id']} [{_where(en)}] \"{en['quote']}\""
                if not en["current"]:
                    line += "  (earlier version)"
                out.append(line)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- main


def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    try:
        opts, names = _parse(verb, argv[1:])
        if verb == "report":
            since_d, until_d = _window(opts, now)
        elif verb == "review":
            below = _below(opts)
    except _Usage:
        sys.stderr.write(_USAGE[verb])
        return 3

    cfgmod = _load("fp-config", repo_root)
    led = _load("fact-ledger", repo_root)
    try:
        workspace = cfgmod.find_workspace(opts.get("--workspace", "."))
        config = cfgmod.load_config(workspace)
    except cfgmod.ConfigError as e:
        return _err(str(e), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _err(f"{verb} supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _err(f"no database at {path}; run factpull build first", 1)

    as_json = "--json" in opts
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            tables = _tables(con)
            if not set(_REQUIRED) <= tables:
                return _err(f"no claims in {path}; build with conversation or document sources first", 1)
            norm = led.normalize
            if verb == "review":
                data = _load_data(con, tables, norm, False)
                text = _review(data, below, as_json)
            else:
                ledger = led.read(os.path.join(workspace, ".factpull", "ledger"))
                data = _load_data(con, tables, norm, verb == "history")
                open_for = _open_lookup(con, ledger)
                if verb == "report":
                    text = _report(con, tables, data, norm, open_for, since_d, until_d, as_json)
                else:
                    text = _history(data, norm, open_for, names[0], opts.get("--type"), as_json)
        finally:
            con.close()
    except _Fail as e:
        return _err(str(e), 1)
    except (duckdb.Error, led.LedgerError) as e:
        return _err(_clean(e), 1)
    sys.stdout.write(text)
    return 0
