"""Report Task: the `report`, `review` and `history` verbs."""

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

_OPTIONS = {
    "report": {"--since": True, "--until": True, "--json": False, "--workspace": True},
    "review": {"--below": True, "--json": False, "--workspace": True},
    "history": {"--type": True, "--json": False, "--workspace": True},
}

_REQUIRED = ("claim", "observation", "extraction_run", "discrepancy")

_UTC = _dt.timezone.utc


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _is_date(s):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s):
        return False
    try:
        _dt.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _parse(argv, today):
    verb = argv[0]
    known = _OPTIONS[verb]
    opts, pos, i = {}, [], 1
    while i < len(argv):
        a = argv[i]
        if a in known:
            if a in opts:
                return None
            if known[a]:
                if i + 1 >= len(argv):
                    return None
                opts[a] = argv[i + 1]
                i += 2
                continue
            opts[a] = True
        elif a.startswith("-"):
            return None
        else:
            pos.append(a)
        i += 1
    if len(pos) != (1 if verb == "history" else 0):
        return None
    extra = {}
    if verb == "report":
        for k in ("--since", "--until"):
            if k in opts and not _is_date(opts[k]):
                return None
        since = opts.get("--since")
        until = opts.get("--until")
        week = _dt.timedelta(days=6)
        if since is None and until is None:
            until = today
            since = until - week
        elif until is None:
            since = _dt.date.fromisoformat(since)
            until = since + week
        elif since is None:
            until = _dt.date.fromisoformat(until)
            since = until - week
        else:
            since = _dt.date.fromisoformat(since)
            until = _dt.date.fromisoformat(until)
        if since > until:
            return None
        extra = {"since": since, "until": until}
    elif verb == "review":
        try:
            below = float(opts.get("--below", "0.7"))
        except ValueError:
            return None
        if not 0 < below <= 1:
            return None
        extra = {"below": below}
    return opts, pos, extra


def _fail(message, code):
    sys.stderr.write("factpull: %s\n" % message)
    return code


def _utc(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = _dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    if v.tzinfo is None:
        return v.replace(tzinfo=_UTC)
    return v.astimezone(_UTC)


def _read(con, verb):
    tables = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    }
    if not set(_REQUIRED) <= tables:
        return None
    cols = {}
    for t, c in con.execute(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'main'"
    ).fetchall():
        cols.setdefault(t, set()).add(c)

    def rows(table, names, tail=""):
        if table not in tables:
            return []
        sql = "SELECT " + ", ".join('"%s"' % n for n in names) + ' FROM main."%s"' % table + tail
        return [dict(zip(names, r)) for r in con.execute(sql).fetchall()]

    run_cols = ["run_id", "source_id", "content_hash", "model_name", "prompt_version", "started_at"]
    if "kind" in cols["extraction_run"]:
        run_cols.append("kind")
    obs_cols = ["observation_id", "run_id", "claim_key", "source_id", "message_id", "location", "quote", "confidence"]
    if verb == "history":
        have = cols["observation"]
        obs_cols += ["value", "target_name"]
        if "stated_value" in have and "correction_id" in have:
            obs_cols += ["stated_value", "correction_id"]
        if "entered_by" in have:
            obs_cols.append("entered_by")
    return {
        "runs": rows("extraction_run", run_cols),
        "observation": rows("observation", obs_cols),
        "claim": rows(
            "claim",
            ["claim_key", "kind", "entity_type", "entity_name", "subject", "target_name", "current_value", "first_seen"],
            ' WHERE "support" > 0 ORDER BY rowid',
        ),
        "discrepancy": rows("discrepancy", ["discrepancy_id", "claim_key", "status"]),
        "message": rows("message", ["message_id", "conversation_id", "sent_at"]),
        "conversation": rows("conversation", ["conversation_id", "started_at"]),
        "claim_value": rows("claim_value", ["claim_key", "value", "first_seen"]),
    }


def _base(data, norm):
    latest = {}
    for r in data["runs"]:
        if r.get("kind") == "correction":
            continue
        best = latest.get(r["source_id"])
        if best is None or (_utc(r["started_at"]), r["run_id"]) > (_utc(best["started_at"]), best["run_id"]):
            latest[r["source_id"]] = r
    current = set()
    for r in data["runs"]:
        top = latest.get(r["source_id"])
        if top is None:
            continue
        if r.get("kind") == "correction":
            fields = ("content_hash",)
        else:
            fields = ("content_hash", "model_name", "prompt_version")
        if all(r[f] == top[f] for f in fields):
            current.add(r["run_id"])
    msgs = {m["message_id"]: m for m in data["message"]}
    convs = {c["conversation_id"]: c["started_at"] for c in data["conversation"]}
    all_obs, cur_obs = {}, {}
    for o in data["observation"]:
        m = msgs.get(o["message_id"])
        if m is None:
            said = None
        elif m["sent_at"] is not None:
            said = m["sent_at"]
        else:
            said = convs.get(m["conversation_id"])
        o["_said"] = _utc(said)
        o["_current"] = o["run_id"] in current
        all_obs.setdefault(o["claim_key"], []).append(o)
        if o["_current"]:
            cur_obs.setdefault(o["claim_key"], []).append(o)
    claims = data["claim"]
    for c in claims:
        c["_pair"] = (norm(c["entity_type"]), norm(c["entity_name"]))
        c["_subject"] = norm(c["subject"])
    return {"claims": claims, "all_obs": all_obs, "cur_obs": cur_obs}


def _entities(b, data, norm, ledger):
    by_pair = {}
    for c in b["claims"]:
        by_pair.setdefault(c["_pair"], []).append(c)
    cv = {}
    for v in data["claim_value"]:
        cv.setdefault(v["claim_key"], []).append(v)
    last = {}
    for ev in _get(ledger, "events"):
        last[_get(ev, "discrepancy_id")] = _get(ev, "action")
    open_by_key = {}
    for d in data["discrepancy"]:
        did = d["discrepancy_id"]
        status = STATUS_BY_ACTION[last[did]] if did in last else d["status"]
        if status == "open":
            open_by_key.setdefault(d["claim_key"], []).append(did)
    ents = []
    for pair, cs in by_pair.items():
        head = next((c for c in cs if c["kind"] == "entity"), None)
        if head is not None:
            key = head["claim_key"]
            obs = b["cur_obs"].get(key, [])
            first_seen = _utc(head["first_seen"])
            wordings = [
                v["value"]
                for v in sorted(cv.get(key, []), key=lambda v: (_utc(v["first_seen"]), v["value"]))
                if norm(v["value"]) != pair[1]
            ]
        else:
            head = cs[0]
            key = "entity|%s|%s" % pair
            obs = [o for c in cs for o in b["cur_obs"].get(c["claim_key"], [])]
            first_seen = min(_utc(c["first_seen"]) for c in cs)
            wordings = []
        saids = [o["_said"] for o in obs if o["_said"] is not None]
        if saids:
            date, source = min(saids).date().isoformat(), "said"
        else:
            date, source = first_seen.date().isoformat(), "first_read"
        keys = dict.fromkeys(c["claim_key"] for c in cs)
        opened = sorted(i for k in keys for i in open_by_key.get(k, []))
        ents.append({
            "claim_key": key,
            "entity_type": head["entity_type"],
            "entity_name": head["entity_name"],
            "pair": pair,
            "claims": [c for c in cs if c["kind"] in ("attribute", "relationship")],
            "obs": obs,
            "date": date,
            "date_source": source,
            "wordings": wordings,
            "open": opened,
        })
    return ents


def _ev(o):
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
        return "message %s" % e["message_id"]
    return e["location"]


def _said_key(o):
    return (o["_said"] is None, o["_said"] or 0, o["observation_id"])


def _dedupe(names, norm):
    seen, out = set(), []
    for n in names:
        k = norm(n)
        if k not in seen:
            seen.add(k)
            out.append(n)
    return out


def _first(claims, subject):
    return next((c["current_value"] for c in claims if c["_subject"] == subject), None)


def _tail(lines, evidence, wordings, opened):
    if evidence:
        e = evidence[0]
        lines.append('    "%s" %s [%s]' % (e["quote"], e["source_id"], _where(e)))
    if wordings:
        lines.append("    also worded as: " + ", ".join('"%s"' % w for w in wordings))
    if opened:
        lines.append("    open discrepancies: " + ", ".join(opened))


def _dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _report(b, ents, norm, since, until, as_json):
    s, u = since.isoformat(), until.isoformat()
    retired = {
        norm(c["target_name"])
        for c in b["claims"]
        if c["kind"] == "relationship" and c["_pair"][0] == "decision" and c["_subject"] == "supersedes"
    }
    decisions, items = [], []
    for e in ents:
        attrs = [c for c in e["claims"] if c["kind"] == "attribute"]
        rels = [c for c in e["claims"] if c["kind"] == "relationship"]
        evidence = [_ev(o) for o in sorted(e["obs"], key=_said_key)]
        if e["pair"][0] == "decision" and e["pair"][1] not in retired and s <= e["date"] <= u:
            decisions.append(((e["date"], e["pair"][1], e["claim_key"]), {
                "claim_key": e["claim_key"],
                "name": e["entity_name"],
                "date": e["date"],
                "date_source": e["date_source"],
                "attributes": [{"name": c["subject"], "value": c["current_value"]} for c in attrs],
                "decided_by": _dedupe([c["target_name"] for c in rels if c["_subject"] == "decided_by"], norm),
                "open_discrepancies": e["open"],
                "evidence": evidence,
                "also_worded_as": e["wordings"],
            }))
        elif e["pair"][0] == "action_item" and e["date"] <= u:
            status = _first(attrs, "status")
            if norm(status) in DONE:
                continue
            owners = _dedupe([c["target_name"] for c in rels if c["_subject"] == "owned_by"], norm)
            owner = ", ".join(owners) if owners else _first(attrs, "owner")
            due = _first(attrs, "due_date")
            dated = _is_date(str(due))
            overdue = dated and str(due) < u
            if overdue:
                group = (0, str(due))
            elif dated:
                group = (1, str(due))
            else:
                group = (2, e["date"])
            items.append((group + (e["pair"][1], e["claim_key"]), {
                "claim_key": e["claim_key"],
                "name": e["entity_name"],
                "date": e["date"],
                "date_source": e["date_source"],
                "owner": owner,
                "due": due,
                "status": status,
                "overdue": overdue,
                "new": s <= e["date"] <= u,
                "open_discrepancies": e["open"],
                "evidence": evidence,
                "also_worded_as": e["wordings"],
            }))
    decs = [d for _, d in sorted(decisions, key=lambda t: t[0])]
    its = [d for _, d in sorted(items, key=lambda t: t[0])]
    if as_json:
        return _dump({"since": s, "until": u, "decisions": decs, "action_items": its})
    lines = ["Decisions and open action items, %s to %s" % (s, u), "", "Decisions (%d)" % len(decs)]
    for d in decs:
        head = "- " + d["date"] + (" (first read)" if d["date_source"] == "first_read" else "") + "  " + d["name"]
        if d["attributes"]:
            head += " (" + "; ".join("%s: %s" % (a["name"], a["value"]) for a in d["attributes"]) + ")"
        if d["decided_by"]:
            head += ", decided by " + ", ".join(d["decided_by"])
        lines.append(head)
        _tail(lines, d["evidence"], d["also_worded_as"], d["open_discrepancies"])
    if not decs:
        lines.append("- none")
    k = sum(1 for i in its if i["overdue"])
    lines += ["", "Open action items (%d%s)" % (len(its), ", %d overdue" % k if k else "")]
    for i in its:
        head = "- %s  owner: %s  due: %s" % (
            i["name"],
            "-" if i["owner"] is None else i["owner"],
            "-" if i["due"] is None else i["due"],
        )
        if i["status"] is not None:
            head += "  status: %s" % i["status"]
        if i["overdue"]:
            head += "  OVERDUE"
        if i["new"]:
            head += "  NEW"
        lines.append(head)
        _tail(lines, i["evidence"], i["also_worded_as"], i["open_discrepancies"])
    if not its:
        lines.append("- none")
    return "".join(line + "\n" for line in lines)


def _review(b, below, as_json):
    listed = []
    for c in b["claims"]:
        obs = b["cur_obs"].get(c["claim_key"])
        if not obs:
            continue
        evidence = [_ev(o) for o in obs]
        conf = max(e["confidence"] for e in evidence)
        if conf < below:
            evidence.sort(key=lambda e: (-e["confidence"], e["observation_id"]))
            listed.append((conf, c, evidence))
    listed.sort(key=lambda t: (t[0], t[1]["claim_key"]))
    if as_json:
        return _dump([
            {
                "claim_key": c["claim_key"],
                "kind": c["kind"],
                "entity_type": c["entity_type"],
                "entity_name": c["entity_name"],
                "subject": c["subject"],
                "target_name": c["target_name"],
                "current_value": c["current_value"],
                "confidence": conf,
                "evidence": evidence,
            }
            for conf, c, evidence in listed
        ])
    lines = []
    for conf, c, evidence in listed:
        line = '%s  %s  %s  %s "%s"' % (c["claim_key"], format(conf, ".2f"), c["kind"], c["entity_type"], c["entity_name"])
        if c["subject"] is not None:
            line += " %s" % c["subject"]
        if c["target_name"] is not None:
            line += ' -> "%s"' % c["target_name"]
        if c["kind"] == "attribute":
            line += " = %s" % c["current_value"]
        lines.append(line)
        for e in evidence:
            lines.append('  evidence: %s [%s] %s: "%s"' % (e["source_id"], _where(e), format(e["confidence"], ".2f"), e["quote"]))
    n = len(listed)
    lines.append("%d %s to review (best confidence below %s)" % (n, "claim" if n == 1 else "claims", format(below, "g")))
    return "".join(line + "\n" for line in lines)


def _timeline(b, c):
    out, seen = [], {}
    for o in sorted(b["all_obs"].get(c["claim_key"], []), key=_said_key):
        said = o["_said"]
        e = {
            "value": o["value"] if c["kind"] == "attribute" else o["target_name"],
            "source_id": o["source_id"],
            "message_id": o["message_id"],
            "location": o["location"],
            "quote": o["quote"],
            "said": said.strftime("%Y-%m-%dT%H:%M:%SZ") if said is not None else None,
            "current": o["_current"],
            "stated": o.get("stated_value") if o.get("correction_id") is not None else None,
            "entered_by": o.get("entered_by"),
        }
        k = (e["value"], e["source_id"], e["message_id"], e["location"])
        if k in seen:
            seen[k][0]["current"] = seen[k][0]["current"] or e["current"]
            continue
        seen[k] = (e, said)
        out.append((e, said))
    return out


def _history(b, ents, norm, name, type_, as_json):
    pool = [e for e in ents if type_ is None or e["pair"][0] == norm(type_)]
    matches = [e for e in pool if e["pair"][1] == norm(name)]
    if not matches:
        cands = sorted({e["pair"][1] for e in pool})
        close = difflib.get_close_matches(norm(name), cands, n=5, cutoff=0.6)
        names = [next(e["entity_name"] for e in pool if e["pair"][1] == n) for n in close]
        message = "no entity named %s" % name
        if names:
            message += "; closest: " + ", ".join(names)
        return None, message
    items, blocks = [], []
    for ent in matches:
        pair = ent["pair"]
        replaced = _dedupe([
            c["entity_name"]
            for c in b["claims"]
            if c["kind"] == "relationship"
            and c["_subject"] == "supersedes"
            and c["_pair"][0] == pair[0]
            and norm(c["target_name"]) == pair[1]
        ], norm)
        claims = [(c, _timeline(b, c)) for c in ent["claims"]]
        items.append({
            "claim_key": ent["claim_key"],
            "entity_type": ent["entity_type"],
            "name": ent["entity_name"],
            "date": ent["date"],
            "date_source": ent["date_source"],
            "replaced_by": replaced,
            "open_discrepancies": ent["open"],
            "claims": [
                {
                    "claim_key": c["claim_key"],
                    "kind": c["kind"],
                    "subject": c["subject"],
                    "target_name": c["target_name"],
                    "current_value": c["current_value"],
                    "timeline": [e for e, _ in tl],
                }
                for c, tl in claims
            ],
        })
        head = '%s "%s"  %s' % (ent["entity_type"], ent["entity_name"], ent["date"])
        if ent["date_source"] == "first_read":
            head += " (first read)"
        if replaced:
            head += "  replaced by " + ", ".join(replaced)
        lines = [head]
        if ent["open"]:
            lines.append("  open discrepancies: " + ", ".join(ent["open"]))
        for c, tl in claims:
            if c["kind"] == "attribute":
                lines.append("  %s: %s" % (c["subject"], c["current_value"]))
            else:
                lines.append('  %s -> "%s"' % (c["subject"], c["target_name"]))
            for e, said in tl:
                value = "-" if e["value"] is None else str(e["value"])
                if e["stated"] is not None:
                    value += " (corrected; stated %s)" % e["stated"]
                elif e["entered_by"] is not None:
                    value += " (entered by %s)" % e["entered_by"]
                line = '    %s  %s  %s [%s] "%s"' % (
                    said.strftime("%Y-%m-%d %H:%M") if said is not None else "undated",
                    value,
                    e["source_id"],
                    _where(e),
                    e["quote"],
                )
                if not e["current"]:
                    line += "  (earlier version)"
                lines.append(line)
        blocks.append("".join(line + "\n" for line in lines))
    if as_json:
        return _dump(items), None
    return "\n".join(blocks), None


def main(argv, *, repo_root=".", now=None):
    if now is None:
        now = _dt.datetime.now(_UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = _dt.date.fromisoformat(now[:10])
    verb = argv[0]
    parsed = _parse(argv, today)
    if parsed is None:
        sys.stderr.write(_USAGE[verb])
        return 3
    opts, pos, extra = parsed
    fp_config = _load("fp_config", "fp-config", repo_root)
    fact_ledger = _load("fact_ledger", "fact-ledger", repo_root)
    try:
        workspace = fp_config.find_workspace(opts.get("--workspace", os.getcwd()))
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        return _fail(str(exc), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail("%s supports only the duckdb target" % verb, 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail("no database at %s; run factpull build first" % path, 1)
    norm = fact_ledger.normalize
    as_json = "--json" in opts
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            data = _read(con, verb)
        finally:
            con.close()
        if data is None:
            return _fail("no claims in %s; build with conversation or document sources first" % path, 1)
        ledger = None
        if verb != "review":
            ledger = fact_ledger.read(os.path.join(workspace, ".factpull", "ledger"))
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        return _fail(re.sub(r"\s*\n\s*", " ", str(exc)).strip(), 1)
    b = _base(data, norm)
    if verb == "review":
        sys.stdout.write(_review(b, extra["below"], as_json))
        return 0
    ents = _entities(b, data, norm, ledger)
    if verb == "report":
        sys.stdout.write(_report(b, ents, norm, extra["since"], extra["until"], as_json))
        return 0
    text, error = _history(b, ents, norm, pos[0], opts.get("--type"), as_json)
    if error is not None:
        return _fail(error, 1)
    sys.stdout.write(text)
    return 0
