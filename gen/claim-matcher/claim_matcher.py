"""Claim matcher: decides which observations are about the same claim."""

import importlib.util
import os
import sys

ALIGN_PROMPT = (
    "Each numbered line is a claimed value of a property of some thing, with the words it comes "
    "from and its source. The same thing may be named differently on different lines. Group the "
    "lines that state the same property of the same real-world thing, so that their values ought "
    "to agree: a later line may repeat, update or correct an earlier one. Put a line in at most "
    "one group and leave it out unless it clearly belongs with another line. Return each group as "
    "its line numbers with your confidence from 0 to 1."
)

ALIGN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["groups"],
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["members", "confidence"],
                "properties": {
                    "members": {"type": "array", "items": {"type": "integer"}},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}

BATCH = 300
MIN_CONFIDENCE = 0.7

CONTRA_PROMPT = (
    "Each numbered line is a claim taken from a conversation: a decision, action item, commitment, "
    "risk, answer or property value, with the words it comes from and its source. Find pairs of "
    "lines from different sources that cannot both be true now, because one reverses, corrects or "
    "replaces what the other says about the same thing, for example a different owner, amount, "
    "date or outcome. Ignore pairs that only add detail or that concern different things. Return "
    "each pair as its two line numbers with your confidence from 0 to 1."
)

CONTRA_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["pairs"],
    "properties": {
        "pairs": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["a", "b", "confidence"],
                "properties": {
                    "a": {"type": "integer"},
                    "b": {"type": "integer"},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}

CONTRA_TYPES = ("decision", "action_item", "commitment", "risk", "answer")

JUDGE_PROMPT = (
    "Each numbered line is one property of one thing, followed by the different values that "
    "sources gave for it, each with the words it comes from and its source. Judge each line's "
    "values. Answer \"same\" when they say the same thing in different words, for example "
    "\"mostly plastic\" and \"plastic\", or \"$5 MM\" and \"5 million dollars\", and give the one "
    "value to keep. Answer \"different\" when they are not values of one property at all, so they "
    "should not be compared, for example a count of colours and a colour, or the height of one "
    "part and the thickness of another. Answer \"conflict\" when they disagree about the same "
    "property. Return one judgment per line: its number, the verdict, the value to keep for "
    "\"same\" (otherwise an empty string), and your confidence from 0 to 1."
)

JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["judgments"],
    "properties": {
        "judgments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["n", "verdict", "value", "confidence"],
                "properties": {
                    "n": {"type": "integer"},
                    "verdict": {"enum": ["same", "different", "conflict"]},
                    "value": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}

VERDICTS = ("same", "different", "conflict")


# ---------------------------------------------------------------- helpers

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == real:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _text(value):
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def _batches(items):
    return [items[i:i + BATCH] for i in range(0, len(items), BATCH)]


def _entity_key(fl, entity_type, entity_name):
    return fl.claim_key({"kind": "entity", "entity_type": entity_type, "entity_name": entity_name})


def _runs_by_id(ledger):
    return {r["run_id"]: r for r in _get(ledger, "runs")}


def _source(runs, obs):
    return runs[obs["run_id"]]["source_id"]


def _is_current(runs, obs, current):
    run = runs[obs["run_id"]]
    return run["content_hash"] == current.get(run["source_id"])


def same_span(a, b):
    la = a["location"]
    lb = b["location"]
    overlap = min(la["end"], lb["end"]) - max(la["start"], lb["start"])
    shorter = min(la["end"] - la["start"], lb["end"] - lb["start"])
    return overlap > 0 and 2 * overlap >= shorter


# ---------------------------------------------------------------- canonicalize

def canonicalize(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    runs_list = _get(ledger, "runs")
    events = _get(ledger, "events")
    observations = _get(ledger, "observations")
    runs = _runs_by_id(ledger)

    # Step 1: entity aliases from shared evidence.
    entity_obs = []
    counts = {}
    first_seen = {}
    for obs in observations:
        fact = obs["fact"]
        if fact["kind"] != "entity":
            continue
        key = _entity_key(fl, fact["entity_type"], fact["entity_name"])
        entity_obs.append((obs, key))
        counts[key] = counts.get(key, 0) + 1
        if key not in first_seen:
            first_seen[key] = len(first_seen)

    parent = {}

    def find(k):
        while parent.get(k, k) != k:
            k = parent[k]
        return k

    for i, (oa, ka) in enumerate(entity_obs):
        ra = runs[oa["run_id"]]
        for ob, kb in entity_obs[i + 1:]:
            rb = runs[ob["run_id"]]
            if (oa["fact"]["entity_type"] == ob["fact"]["entity_type"]
                    and ka != kb
                    and oa["run_id"] != ob["run_id"]
                    and ra["source_id"] == rb["source_id"]
                    and ra["content_hash"] == rb["content_hash"]
                    and same_span(oa["fact"]["evidence"], ob["fact"]["evidence"])):
                pa, pb = find(ka), find(kb)
                if pa != pb:
                    parent[pb] = pa
                parent.setdefault(ka, ka)
                parent.setdefault(kb, kb)

    groups = {}
    for key in parent:
        groups.setdefault(find(key), []).append(key)
    canon = {}
    for members in groups.values():
        head = max(members, key=lambda k: (counts[k], -first_seen[k]))
        for m in members:
            canon[m] = head

    def canonical(entity_type, entity_name):
        key = _entity_key(fl, entity_type, entity_name)
        return canon.get(key, key)

    def name_of(key, entity_type):
        return key[len("entity|" + str(entity_type) + "|"):]

    result = []
    for obs in observations:
        fact = obs["fact"]
        subject = canonical(fact["entity_type"], fact["entity_name"])
        new_fact = dict(fact)
        new_fact["entity_name"] = name_of(subject, fact["entity_type"])
        target = None
        if fact["kind"] == "relationship":
            target = canonical(fact["target_type"], fact["target_name"])
            new_fact["target_name"] = name_of(target, fact["target_type"])
        new = dict(obs)
        new["raw_claim_key"] = obs["claim_key"]
        new["entity_key"] = subject
        new["target_key"] = target
        new["claim_key"] = fl.claim_key(new_fact)
        result.append(new)

    # Step 2: matched attribute claims.
    if model is not None:
        first = {}
        for new in result:
            if new["fact"]["kind"] == "attribute" and _is_current(runs, new, current):
                first.setdefault(new["claim_key"], new)
        candidates = list(first)
        if len(candidates) >= 2:
            if call is None:
                call = _load("llm-client", repo_root).call
            remap = {}
            for batch in _batches(candidates):
                lines = []
                for n, key in enumerate(batch, 1):
                    o = first[key]
                    f = o["fact"]
                    lines.append('%d. %s "%s": %s = %s | "%s" | %s' % (
                        n, f["entity_type"], f["entity_name"], f["attribute"],
                        _text(f["value"]), f["evidence"]["quote"], _source(runs, o)))
                reply = call(ALIGN_PROMPT, "\n".join(lines), ALIGN_SCHEMA,
                             model=model, cache_dir=cache_dir)
                used = set()
                for group in _get(reply, "groups"):
                    if _get(group, "confidence") < MIN_CONFIDENCE:
                        continue
                    members = []
                    for m in _get(group, "members"):
                        if 1 <= m <= len(batch) and m not in members and m not in used:
                            members.append(m)
                    if len(members) < 2:
                        continue
                    used.update(members)
                    head = batch[min(members) - 1]
                    for m in members:
                        if batch[m - 1] != head:
                            remap[batch[m - 1]] = head
            for new in result:
                new["claim_key"] = remap.get(new["claim_key"], new["claim_key"])

    return fl.Ledger(runs=runs_list, observations=result, events=events)


# ---------------------------------------------------------------- contradictions

def find_contradictions(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    if model is None:
        return []
    runs = _runs_by_id(ledger)
    first = {}
    for obs in _get(ledger, "observations"):
        fact = obs["fact"]
        if not _is_current(runs, obs, current):
            continue
        if fact["kind"] == "attribute" or (
                fact["kind"] == "entity" and fact["entity_type"] in CONTRA_TYPES):
            first.setdefault(obs["claim_key"], obs)
    candidates = list(first)
    if len(candidates) < 2:
        return []
    if call is None:
        call = _load("llm-client", repo_root).call
    out = []
    seen = set()
    for batch in _batches(candidates):
        lines = []
        for n, key in enumerate(batch, 1):
            o = first[key]
            f = o["fact"]
            line = '%d. %s "%s"' % (n, f["entity_type"], f["entity_name"])
            if f["kind"] == "attribute":
                line += ": %s = %s" % (f["attribute"], _text(f["value"]))
            line += ' | "%s" | %s' % (f["evidence"]["quote"], _source(runs, o))
            lines.append(line)
        reply = call(CONTRA_PROMPT, "\n".join(lines), CONTRA_SCHEMA,
                     model=model, cache_dir=cache_dir)
        for pair in _get(reply, "pairs"):
            a = _get(pair, "a")
            b = _get(pair, "b")
            if (_get(pair, "confidence") >= MIN_CONFIDENCE and a != b
                    and 1 <= a <= len(batch) and 1 <= b <= len(batch)):
                ka, kb = batch[a - 1], batch[b - 1]
                if _source(runs, first[ka]) == _source(runs, first[kb]):
                    continue
                if (ka, kb) in seen or (kb, ka) in seen:
                    continue
                seen.add((ka, kb))
                out.append([ka, kb])
    return out


# ---------------------------------------------------------------- value judgments

def judge_values(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    if model is None:
        return {}
    fl = _load("fact-ledger", repo_root)
    runs = _runs_by_id(ledger)
    values = {}
    for obs in _get(ledger, "observations"):
        fact = obs["fact"]
        if fact["kind"] == "attribute" and _is_current(runs, obs, current):
            per = values.setdefault(obs["claim_key"], {})
            per.setdefault(fl.normalize(_text(fact["value"])), obs)
    candidates = [k for k, per in values.items() if len(per) >= 2]
    if not candidates:
        return {}
    if call is None:
        call = _load("llm-client", repo_root).call
    out = {}
    for batch in _batches(candidates):
        lines = []
        for n, key in enumerate(batch, 1):
            obs_list = list(values[key].values())
            f = obs_list[0]["fact"]
            line = '%d. %s "%s": %s |' % (n, f["entity_type"], f["entity_name"], f["attribute"])
            for o in obs_list:
                line += ' "%s" ("%s", %s);' % (
                    _text(o["fact"]["value"]), o["fact"]["evidence"]["quote"], _source(runs, o))
            lines.append(line)
        reply = call(JUDGE_PROMPT, "\n".join(lines), JUDGE_SCHEMA,
                     model=model, cache_dir=cache_dir)
        judgments = _get(reply, "judgments")
        if not isinstance(judgments, list):
            judgments = []
        named = set()
        for j in judgments:
            n = _get(j, "n")
            earlier = n in named
            named.add(n)
            verdict = _get(j, "verdict")
            if (not earlier and 1 <= n <= len(batch) and verdict in VERDICTS
                    and _get(j, "confidence") >= MIN_CONFIDENCE):
                value = (_get(j, "value") or None) if verdict == "same" else None
                out[batch[n - 1]] = {"verdict": verdict, "value": value}
    return out
