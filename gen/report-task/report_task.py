"""Report Task: the `report`, `review` and `history` verbs."""

import difflib
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import duckdb

DONE = ("done", "complete", "completed", "closed", "finished", "resolved", "cancelled", "canceled")
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}

_USAGE = {
    "report": "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n",
    "review": "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n",
    "history": "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n",
}

# option -> whether it takes a value
_OPTIONS = {
    "report": {"--since": True, "--until": True, "--json": False, "--workspace": True},
    "review": {"--below": True, "--json": False, "--workspace": True},
    "history": {"--type": True, "--json": False, "--workspace": True},
}

_REQUIRED = ("claim", "observation", "extraction_run", "discrepancy")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


# ---------------------------------------------------------------- loading

def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen":
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent
    return os.path.dirname(directory)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name)


# ---------------------------------------------------------------- arguments

def _usage(verb):
    sys.stderr.write(_USAGE[verb])
    return 3


def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _parse(verb, args):
    spec = _OPTIONS[verb]
    opts = {}
    names = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in spec:
            if arg in opts:
                return None
            if spec[arg]:
                if i + 1 == len(args):
                    return None
                opts[arg] = args[i + 1]
                i += 2
                continue
            opts[arg] = True
        elif arg.startswith("-") or verb != "history" or names:
            return None
        else:
            names.append(arg)
        i += 1
    if verb == "history" and not names:
        return None
    return opts, names


def _date(text):
    if not _DATE_RE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _window(opts, now):
    given = {}
    for key in ("--since", "--until"):
        if key in opts:
            day = _date(opts[key])
            if day is None:
                return None
            given[key] = day
    since = given.get("--since")
    until = given.get("--until")
    if since is None and until is None:
        if now is None:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        until = date.fromisoformat(now[:10])
    if until is None:
        until = since + timedelta(days=6)
    if since is None:
        since = until - timedelta(days=6)
    if since > until:
        return None
    return since.isoformat(), until.isoformat()


def _below(opts):
    try:
        value = float(opts.get("--below", "0.7"))
    except ValueError:
        return None
    return value if 0 < value <= 1 else None


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    parsed = _parse(verb, argv[1:])
    if parsed is None:
        return _usage(verb)
    opts, names = parsed
    window = None
    below = None
    if verb == "report":
        window = _window(opts, now)
        if window is None:
            return _usage(verb)
    if verb == "review":
        below = _below(opts)
        if below is None:
            return _usage(verb)

    fp_config = _load("fp-config", repo_root)
    fact_ledger = _load("fact-ledger", repo_root)
    try:
        workspace = fp_config.find_workspace(opts.get("--workspace") or os.getcwd())
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        return _fail(str(exc), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail(f"{verb} supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail(f"no database at {path}; run factpull build first", 1)
    try:
        return _run(verb, opts, names, window, below, path, workspace, fact_ledger)
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        return _fail(re.sub(r"\s*\n\s*", " ", str(exc)).strip(), 1)


# ---------------------------------------------------------------- reading

def _read(con, tables, with_values):
    def rows(sql):
        return con.execute(sql).fetchall()

    extra = ", value, target_name" if with_values else ""
    return {
        "runs": rows("SELECT run_id, source_id, started_at, content_hash, model_name, prompt_version "
                     "FROM main.extraction_run"),
        "observations": rows("SELECT observation_id, run_id, claim_key, source_id, message_id, location, "
                             "quote, confidence" + extra + " FROM main.observation"),
        "claims": rows("SELECT claim_key, kind, entity_type, entity_name, subject, target_name, "
                       "current_value, first_seen FROM main.claim WHERE support > 0 ORDER BY rowid"),
        "discrepancies": rows("SELECT discrepancy_id, claim_key, status FROM main.discrepancy"),
        "messages": rows("SELECT message_id, conversation_id, sent_at FROM main.message")
        if "message" in tables else [],
        "conversations": rows("SELECT conversation_id, started_at FROM main.conversation")
        if "conversation" in tables else [],
        "claim_values": rows("SELECT claim_key, value, first_seen FROM main.claim_value")
        if "claim_value" in tables else [],
    }


def _utc(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _said_key(obs):
    said = obs["said"]
    if said is None:
        return (1, 0, obs["observation_id"])
    return (0, said, obs["observation_id"])


def _evidence(obs):
    return {
        "observation_id": obs["observation_id"],
        "source_id": obs["source_id"],
        "message_id": obs["message_id"],
        "location": obs["location"],
        "quote": obs["quote"],
        "confidence": obs["confidence"],
    }


def _where(item):
    if item["message_id"] is not None:
        return f"message {item['message_id']}"
    return item["location"]


def _first_names(names, norm):
    seen = set()
    kept = []
    for name in names:
        key = norm(name)
        if key not in seen:
            seen.add(key)
            kept.append(name)
    return kept


def _dump(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    return 0


def _write_lines(lines):
    sys.stdout.write("".join(line + "\n" for line in lines))
    return 0


# ---------------------------------------------------------------- model

def _run(verb, opts, names, window, below, path, workspace, fact_ledger):
    norm = fact_ledger.normalize
    con = duckdb.connect(path, read_only=True)
    try:
        tables = {row[0] for row in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}
        if any(table not in tables for table in _REQUIRED):
            return _fail(f"no claims in {path}; build with conversation or document sources first", 1)
        db = _read(con, tables, verb == "history")
    finally:
        con.close()

    # current runs
    latest = {}
    for run_id, source_id, started_at, content_hash, model_name, prompt_version in db["runs"]:
        key = (started_at, run_id)
        best = latest.get(source_id)
        if best is None or key > best[0]:
            latest[source_id] = (key, (content_hash, model_name, prompt_version))
    current_runs = {row[0] for row in db["runs"] if latest[row[1]][1] == (row[3], row[4], row[5])}

    # said times
    conversations = {row[0]: row[1] for row in db["conversations"]}
    said_by_message = {}
    for message_id, conversation_id, sent_at in db["messages"]:
        said_by_message[message_id] = _utc(sent_at if sent_at is not None else conversations.get(conversation_id))

    # observations
    current_obs = {}
    all_obs = {}
    for row in db["observations"]:
        obs = {
            "observation_id": row[0],
            "claim_key": row[2],
            "source_id": row[3],
            "message_id": row[4],
            "location": row[5],
            "quote": row[6],
            "confidence": float(row[7]),
            "said": said_by_message.get(row[4]),
            "current": row[1] in current_runs,
        }
        if verb == "history":
            obs["value"] = row[8]
            obs["target_name"] = row[9]
            all_obs.setdefault(row[2], []).append(obs)
        if obs["current"]:
            current_obs.setdefault(row[2], []).append(obs)

    # claims
    claims = []
    for key, kind, entity_type, entity_name, subject, target_name, current_value, first_seen in db["claims"]:
        claims.append({
            "claim_key": key,
            "kind": kind,
            "entity_type": entity_type,
            "entity_name": entity_name,
            "subject": subject,
            "target_name": target_name,
            "current_value": current_value,
            "first_seen": _utc(first_seen),
            "pair": (norm(entity_type), norm(entity_name)),
            "nsubject": norm(subject),
        })

    if verb == "review":
        return _review(claims, current_obs, below, "--json" in opts)

    claim_values = {}
    for key, value, first_seen in db["claim_values"]:
        claim_values.setdefault(key, []).append((first_seen, value))

    # named entities
    by_pair = {}
    for claim in claims:
        by_pair.setdefault(claim["pair"], []).append(claim)
    entities = []
    for pair, group in by_pair.items():
        entity_claim = next((c for c in group if c["kind"] == "entity"), None)
        if entity_claim is not None:
            observations = current_obs.get(entity_claim["claim_key"], [])
            first_seen = entity_claim["first_seen"]
            wordings = [value for _, value in sorted(
                item for item in claim_values.get(entity_claim["claim_key"], [])
                if norm(item[1]) != pair[1])]
            entity = {"claim_key": entity_claim["claim_key"],
                      "entity_type": entity_claim["entity_type"],
                      "entity_name": entity_claim["entity_name"]}
        else:
            observations = [o for c in group for o in current_obs.get(c["claim_key"], [])]
            first_seen = min(c["first_seen"] for c in group)
            wordings = []
            entity = {"claim_key": f"entity|{pair[0]}|{pair[1]}",
                      "entity_type": group[0]["entity_type"],
                      "entity_name": group[0]["entity_name"]}
        saids = [o["said"] for o in observations if o["said"] is not None]
        if saids:
            entity["date"], entity["date_source"] = min(saids).strftime("%Y-%m-%d"), "said"
        else:
            entity["date"], entity["date_source"] = first_seen.strftime("%Y-%m-%d"), "first_read"
        entity["pair"] = pair
        entity["observations"] = observations
        entity["wordings"] = wordings
        entity["keys"] = [c["claim_key"] for c in group]
        entity["claims"] = [c for c in group if c["kind"] in ("attribute", "relationship")]
        entities.append(entity)

    found = None
    if verb == "history":
        type_name = opts.get("--type")
        pool = [e for e in entities if type_name is None or e["pair"][0] == norm(type_name)]
        wanted = norm(names[0])
        found = [e for e in pool if e["pair"][1] == wanted]
        if not found:
            first = {}
            for e in pool:
                first.setdefault(e["pair"][1], e["entity_name"])
            close = difflib.get_close_matches(wanted, sorted(first), n=5, cutoff=0.6)
            message = f"no entity named {names[0]}"
            if close:
                message += "; closest: " + ", ".join(first[n] for n in close)
            return _fail(message, 1)

    # open discrepancies
    ledger = fact_ledger.read(os.path.join(workspace, ".factpull", "ledger"))
    status_of = {}
    for event in _get(ledger, "events"):
        status_of[_get(event, "discrepancy_id")] = STATUS_BY_ACTION[_get(event, "action")]
    open_by_key = {}
    for discrepancy_id, key, status in db["discrepancies"]:
        if status_of.get(discrepancy_id, status) == "open":
            open_by_key.setdefault(key, []).append(discrepancy_id)
    for entity in entities:
        entity["open"] = sorted(d for k in entity["keys"] for d in open_by_key.get(k, []))

    if verb == "report":
        return _report(entities, claims, norm, window, "--json" in opts)
    return _history(found, claims, all_obs, norm, "--json" in opts)


# ---------------------------------------------------------------- report

def _report(entities, claims, norm, window, as_json):
    since, until = window
    retired = {norm(c["target_name"]) for c in claims
               if c["kind"] == "relationship" and c["pair"][0] == "decision" and c["nsubject"] == "supersedes"}

    def attribute(entity, subject):
        for claim in entity["claims"]:
            if claim["kind"] == "attribute" and claim["nsubject"] == subject:
                return claim["current_value"]
        return None

    def targets(entity, subject):
        return _first_names([c["target_name"] for c in entity["claims"]
                             if c["kind"] == "relationship" and c["nsubject"] == subject], norm)

    decisions = []
    for entity in entities:
        if entity["pair"][0] != "decision" or entity["pair"][1] in retired:
            continue
        if not since <= entity["date"] <= until:
            continue
        decisions.append({
            "claim_key": entity["claim_key"],
            "name": entity["entity_name"],
            "date": entity["date"],
            "date_source": entity["date_source"],
            "attributes": [{"name": c["subject"], "value": c["current_value"]}
                           for c in entity["claims"] if c["kind"] == "attribute"],
            "decided_by": targets(entity, "decided_by"),
            "open_discrepancies": entity["open"],
            "evidence": [_evidence(o) for o in sorted(entity["observations"], key=_said_key)],
            "also_worded_as": entity["wordings"],
            "_order": (entity["date"], entity["pair"][1], entity["claim_key"]),
        })
    decisions.sort(key=lambda d: d["_order"])

    items = []
    for entity in entities:
        if entity["pair"][0] != "action_item" or entity["date"] > until:
            continue
        status = attribute(entity, "status")
        if norm(status) in DONE:
            continue
        owners = targets(entity, "owned_by")
        owner = ", ".join(owners) if owners else attribute(entity, "owner")
        due = attribute(entity, "due_date")
        dated = due is not None and _date(due) is not None
        overdue = dated and due < until
        if overdue:
            order = (0, due)
        elif dated:
            order = (1, due)
        else:
            order = (2, entity["date"])
        items.append({
            "claim_key": entity["claim_key"],
            "name": entity["entity_name"],
            "date": entity["date"],
            "date_source": entity["date_source"],
            "owner": owner,
            "due": due,
            "status": status,
            "overdue": overdue,
            "new": since <= entity["date"] <= until,
            "open_discrepancies": entity["open"],
            "evidence": [_evidence(o) for o in sorted(entity["observations"], key=_said_key)],
            "also_worded_as": entity["wordings"],
            "_order": order + (entity["pair"][1], entity["claim_key"]),
        })
    items.sort(key=lambda i: i["_order"])
    for record in decisions + items:
        del record["_order"]

    if as_json:
        return _dump({"since": since, "until": until, "decisions": decisions, "action_items": items})

    def detail_lines(record):
        lines = []
        if record["evidence"]:
            first = record["evidence"][0]
            lines.append(f'    "{first["quote"]}" {first["source_id"]} [{_where(first)}]')
        if record["also_worded_as"]:
            lines.append("    also worded as: " + ", ".join(f'"{w}"' for w in record["also_worded_as"]))
        if record["open_discrepancies"]:
            lines.append("    open discrepancies: " + ", ".join(record["open_discrepancies"]))
        return lines

    lines = [f"Decisions and open action items, {since} to {until}", "", f"Decisions ({len(decisions)})"]
    for decision in decisions:
        line = f"- {decision['date']}"
        if decision["date_source"] == "first_read":
            line += " (first read)"
        line += f"  {decision['name']}"
        if decision["attributes"]:
            line += " (" + "; ".join(f"{a['name']}: {a['value']}" for a in decision["attributes"]) + ")"
        if decision["decided_by"]:
            line += ", decided by " + ", ".join(decision["decided_by"])
        lines.append(line)
        lines.extend(detail_lines(decision))
    if not decisions:
        lines.append("- none")
    lines.append("")
    overdue_count = sum(1 for item in items if item["overdue"])
    head = f"Open action items ({len(items)}"
    if overdue_count:
        head += f", {overdue_count} overdue"
    lines.append(head + ")")
    for item in items:
        owner = "-" if item["owner"] is None else item["owner"]
        due = "-" if item["due"] is None else item["due"]
        line = f"- {item['name']}  owner: {owner}  due: {due}"
        if item["status"] is not None:
            line += f"  status: {item['status']}"
        if item["overdue"]:
            line += "  OVERDUE"
        if item["new"]:
            line += "  NEW"
        lines.append(line)
        lines.extend(detail_lines(item))
    if not items:
        lines.append("- none")
    return _write_lines(lines)


# ---------------------------------------------------------------- review

def _review(claims, current_obs, below, as_json):
    listed = []
    for claim in claims:
        observations = current_obs.get(claim["claim_key"])
        if not observations:
            continue
        confidence = max(o["confidence"] for o in observations)
        if confidence < below:
            evidence = sorted(observations, key=lambda o: (-o["confidence"], o["observation_id"]))
            listed.append((confidence, claim, [_evidence(o) for o in evidence]))
    listed.sort(key=lambda entry: (entry[0], entry[1]["claim_key"]))

    if as_json:
        return _dump([{
            "claim_key": claim["claim_key"],
            "kind": claim["kind"],
            "entity_type": claim["entity_type"],
            "entity_name": claim["entity_name"],
            "subject": claim["subject"],
            "target_name": claim["target_name"],
            "current_value": claim["current_value"],
            "confidence": confidence,
            "evidence": evidence,
        } for confidence, claim, evidence in listed])

    lines = []
    for confidence, claim, evidence in listed:
        line = (f"{claim['claim_key']}  {format(confidence, '.2f')}  {claim['kind']}  "
                f"{claim['entity_type']} \"{claim['entity_name']}\"")
        if claim["subject"] is not None:
            line += f" {claim['subject']}"
        if claim["target_name"] is not None:
            line += f" -> \"{claim['target_name']}\""
        if claim["kind"] == "attribute":
            line += f" = {claim['current_value']}"
        lines.append(line)
        for item in evidence:
            lines.append(f"  evidence: {item['source_id']} [{_where(item)}] "
                         f"{format(item['confidence'], '.2f')}: \"{item['quote']}\"")
    noun = "claim" if len(listed) == 1 else "claims"
    lines.append(f"{len(listed)} {noun} to review (best confidence below {format(below, 'g')})")
    return _write_lines(lines)


# ---------------------------------------------------------------- history

def _timeline(claim, all_obs):
    entries = []
    seen = {}
    for obs in sorted(all_obs.get(claim["claim_key"], []), key=_said_key):
        value = obs["value"] if claim["kind"] == "attribute" else obs["target_name"]
        key = (value, obs["source_id"], obs["message_id"], obs["location"])
        if key in seen:
            seen[key]["current"] = seen[key]["current"] or obs["current"]
            continue
        entry = {
            "value": value,
            "source_id": obs["source_id"],
            "message_id": obs["message_id"],
            "location": obs["location"],
            "quote": obs["quote"],
            "said": None if obs["said"] is None else obs["said"].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "current": obs["current"],
        }
        seen[key] = entry
        entries.append(entry)
    return entries


def _history(found, claims, all_obs, norm, as_json):
    items = []
    for entity in found:
        replaced_by = _first_names([
            c["entity_name"] for c in claims
            if c["kind"] == "relationship" and c["nsubject"] == "supersedes"
            and c["pair"][0] == entity["pair"][0] and norm(c["target_name"]) == entity["pair"][1]
        ], norm)
        items.append({
            "claim_key": entity["claim_key"],
            "entity_type": entity["entity_type"],
            "name": entity["entity_name"],
            "date": entity["date"],
            "date_source": entity["date_source"],
            "replaced_by": replaced_by,
            "open_discrepancies": entity["open"],
            "claims": [{
                "claim_key": c["claim_key"],
                "kind": c["kind"],
                "subject": c["subject"],
                "target_name": c["target_name"],
                "current_value": c["current_value"],
                "timeline": _timeline(c, all_obs),
            } for c in entity["claims"]],
        })

    if as_json:
        return _dump(items)

    blocks = []
    for item in items:
        head = f"{item['entity_type']} \"{item['name']}\"  {item['date']}"
        if item["date_source"] == "first_read":
            head += " (first read)"
        if item["replaced_by"]:
            head += "  replaced by " + ", ".join(item["replaced_by"])
        lines = [head]
        if item["open_discrepancies"]:
            lines.append("  open discrepancies: " + ", ".join(item["open_discrepancies"]))
        for claim in item["claims"]:
            if claim["kind"] == "attribute":
                lines.append(f"  {claim['subject']}: {claim['current_value']}")
            else:
                lines.append(f"  {claim['subject']} -> \"{claim['target_name']}\"")
            for entry in claim["timeline"]:
                said = "undated" if entry["said"] is None else entry["said"][:10] + " " + entry["said"][11:16]
                value = "-" if entry["value"] is None else entry["value"]
                line = f"    {said}  {value}  {entry['source_id']} [{_where(entry)}] \"{entry['quote']}\""
                if not entry["current"]:
                    line += "  (earlier version)"
                lines.append(line)
        blocks.append("".join(line + "\n" for line in lines))
    sys.stdout.write("\n".join(blocks))
    return 0
