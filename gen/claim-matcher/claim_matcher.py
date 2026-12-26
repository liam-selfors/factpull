"""Claim Matcher: decides which observations are about the same claim."""

import importlib.util
import os
import re
import sys
from collections import Counter

VETO_RULES = ("cooccur", "kind", "quote")
KIND_SHARE = 0.8
BATCH = 300
MIN_CONFIDENCE = 0.7
CONTRA_TYPES = ("decision", "action_item", "commitment", "risk", "answer")
VERDICTS = ("same", "different", "conflict")

ALIGN_PROMPT = (
    "Each numbered line is a claimed value of a property of some thing, with the words it comes "
    "from and its source. The same thing may be named differently on different lines. Group the "
    "lines that state the same property of the same real-world thing, so that their values ought "
    "to agree: a later line may repeat, update or correct an earlier one. Put a line in at most one "
    "group and leave it out unless it clearly belongs with another line. Return each group as its "
    "line numbers with your confidence from 0 to 1."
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


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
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
        return obj.get(key)
    return getattr(obj, key, None)


def _vstr(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


# ---------------------------------------------------------------- helpers

def same_span(a, b):
    la, lb = a["location"], b["location"]
    overlap = min(la["end"], lb["end"]) - max(la["start"], lb["start"])
    shorter = min(la["end"] - la["start"], lb["end"] - lb["start"])
    return overlap > 0 and 2 * overlap >= shorter


def _value_kind(value, persons, normalize, canonical):
    if isinstance(value, bool):
        return "boolean"
    t = normalize(str(value))
    if t in ("true", "false"):
        return "boolean"
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", canonical(t)):
        return "date"
    if re.fullmatch(r"[-+]?[$€£]?\d+(\.\d+)?( ?[a-z%]{1,12})?", t.replace(",", "")):
        return "number"
    if t in persons:
        return "person"
    return "text"


def value_kind(value, persons):
    fl = _load("fact-ledger", ".")
    dd = _load("discrepancy-detector", ".")
    return _value_kind(value, persons, fl.normalize, dd.canonical)


def _entity_key(claim_key, etype, name):
    return claim_key({"kind": "entity", "entity_type": etype, "entity_name": name})


# ---------------------------------------------------------------- canonicalize

def canonicalize(ledger, current, *, model, call=None, cache_dir=None, vetoes=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    claim_key = fl.claim_key
    normalize = fl.normalize
    runs = ledger.runs
    events = ledger.events
    observations = ledger.observations
    run_by_id = {r["run_id"]: r for r in runs}
    obs_runs = [run_by_id[o["run_id"]] for o in observations]

    # Step 1: entity aliases from shared evidence
    count = Counter()
    first_idx = {}
    buckets = {}
    for i, o in enumerate(observations):
        f = o["fact"]
        if f["kind"] != "entity":
            continue
        k = _entity_key(claim_key, f["entity_type"], f["entity_name"])
        count[k] += 1
        if k not in first_idx:
            first_idx[k] = i
        r = obs_runs[i]
        buckets.setdefault((f["entity_type"], r["source_id"], r["content_hash"]), []).append((i, k))

    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    for items in buckets.values():
        for x in range(len(items)):
            i, ki = items[x]
            for y in range(x + 1, len(items)):
                j, kj = items[y]
                if ki == kj or observations[i]["run_id"] == observations[j]["run_id"]:
                    continue
                if not same_span(observations[i]["fact"]["evidence"], observations[j]["fact"]["evidence"]):
                    continue
                ri, rj = find(ki), find(kj)
                if ri != rj:
                    parent[ri] = rj

    groups = {}
    for k in first_idx:
        groups.setdefault(find(k), []).append(k)
    canon = {}
    for members in groups.values():
        head = min(members, key=lambda k: (-count[k], first_idx[k]))
        for k in members:
            canon[k] = head

    def resolve(etype, name):
        k = _entity_key(claim_key, etype, name)
        ck = canon.get(k, k)
        return ck, ck[len("entity|" + etype + "|"):]

    new_obs = []
    for o in observations:
        f = o["fact"]
        ek, ename = resolve(f["entity_type"], f["entity_name"])
        cfact = dict(f, entity_name=ename)
        tk = None
        if f["kind"] == "relationship":
            tk, tname = resolve(f["target_type"], f["target_name"])
            cfact["target_name"] = tname
        n = dict(o)
        n["raw_claim_key"] = o["claim_key"]
        n["entity_key"] = ek
        n["target_key"] = tk
        n["claim_key"] = claim_key(cfact)
        new_obs.append(n)

    result = fl.Ledger(runs=runs, observations=new_obs, events=events)
    if model is None:
        return result

    # Step 2: matched attribute claims
    seen = [
        i for i, o in enumerate(new_obs)
        if o["fact"]["kind"] == "attribute"
        and obs_runs[i]["content_hash"] == current.get(obs_runs[i]["source_id"])
    ]
    cands = []
    first = {}
    for i in seen:
        k = new_obs[i]["claim_key"]
        if k not in first:
            first[k] = i
            cands.append(k)
    if len(cands) < 2:
        return result

    dd = _load("discrepancy-detector", repo_root)
    if call is None:
        call = _load("llm-client", repo_root).call

    persons = set()
    for o in observations:
        f = o["fact"]
        if normalize(f.get("entity_type")) == "person":
            persons.add(normalize(f.get("entity_name")))
        if f["kind"] == "relationship" and normalize(f.get("target_type")) == "person":
            persons.add(normalize(f.get("target_name")))

    slot_runs = {}
    kind_vals = {}
    for i in seen:
        f = new_obs[i]["fact"]
        nt = normalize(f["entity_type"])
        slot = normalize(f["attribute"])
        slot_runs.setdefault(slot, set()).add((new_obs[i]["run_id"], new_obs[i]["entity_key"], nt))
        if f.get("value") is not None:
            kind_vals.setdefault((nt, slot), []).append(f["value"])

    kind_cache = {}

    def slot_kind(nt, slot):
        if (nt, slot) not in kind_cache:
            vals = kind_vals.get((nt, slot), [])
            kind = None
            if vals:
                counts = Counter(_value_kind(v, persons, normalize, dd.canonical) for v in vals)
                for kd, c in counts.items():
                    if c / len(vals) >= KIND_SHARE:
                        kind = kd
                        break
            kind_cache[(nt, slot)] = kind
        return kind_cache[(nt, slot)]

    info = {}
    for k in cands:
        f = new_obs[first[k]]["fact"]
        info[k] = (
            normalize(f["entity_type"]),
            normalize(f["attribute"]),
            normalize(f["evidence"]["quote"]),
            set(re.findall(r"[a-z0-9]+", normalize(str(f.get("value"))))),
        )

    def veto(a, b):
        nta, sa, qa, wa = info[a]
        ntb, sb, qb, wb = info[b]
        if sa == sb:
            return None
        common = slot_runs.get(sa, set()) & slot_runs.get(sb, set())
        if any(x[2] in (nta, ntb) for x in common):
            return "cooccur"
        ka, kb = slot_kind(nta, sa), slot_kind(ntb, sb)
        if ka is not None and kb is not None and ka != kb:
            return "kind"
        if qa == qb and not (wa & wb):
            return "quote"
        return None

    remap = {}
    for start in range(0, len(cands), BATCH):
        batch = cands[start:start + BATCH]
        lines = []
        for n, k in enumerate(batch, 1):
            i = first[k]
            f = new_obs[i]["fact"]
            lines.append('%d. %s "%s": %s = %s | "%s" | %s' % (
                n, f["entity_type"], f["entity_name"], f["attribute"], _vstr(f.get("value")),
                f["evidence"]["quote"], obs_runs[i]["source_id"]))
        reply = call(ALIGN_PROMPT, "\n".join(lines), ALIGN_SCHEMA, model=model, cache_dir=cache_dir)
        used = set()
        for g in _get(reply, "groups") or []:
            conf = _get(g, "confidence")
            if conf < MIN_CONFIDENCE:
                continue
            members = []
            for m in _get(g, "members") or []:
                if 1 <= m <= len(batch) and m not in used and m not in members:
                    members.append(m)
            if len(members) < 2:
                continue
            used.update(members)
            ordered = sorted(members)
            head = batch[ordered[0] - 1]
            joined = [head]
            for m in ordered[1:]:
                k = batch[m - 1]
                hit = None
                for j in joined:
                    rule = veto(j, k)
                    if rule is not None:
                        hit = (rule, j)
                        break
                if hit is None:
                    joined.append(k)
                    remap[k] = head
                elif isinstance(vetoes, list):
                    vetoes.append({"rule": hit[0], "claim_key": hit[1],
                                   "other_claim_key": k, "confidence": conf})

    for o in new_obs:
        if o["claim_key"] in remap:
            o["claim_key"] = remap[o["claim_key"]]
    return result


# ---------------------------------------------------------------- contradictions

def find_contradictions(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    if model is None:
        return []
    run_by_id = {r["run_id"]: r for r in ledger.runs}
    cands = []
    first = {}
    for o in ledger.observations:
        r = run_by_id[o["run_id"]]
        if r["content_hash"] != current.get(r["source_id"]):
            continue
        f = o["fact"]
        if not (f["kind"] == "attribute" or (f["kind"] == "entity" and f["entity_type"] in CONTRA_TYPES)):
            continue
        k = o["claim_key"]
        if k not in first:
            first[k] = (o, r["source_id"])
            cands.append(k)
    if len(cands) < 2:
        return []
    if call is None:
        call = _load("llm-client", repo_root).call

    out = []
    given = set()
    for start in range(0, len(cands), BATCH):
        batch = cands[start:start + BATCH]
        lines = []
        for n, k in enumerate(batch, 1):
            o, src = first[k]
            f = o["fact"]
            line = '%d. %s "%s"' % (n, f["entity_type"], f["entity_name"])
            if f["kind"] == "attribute":
                line += ": %s = %s" % (f["attribute"], _vstr(f.get("value")))
            line += ' | "%s" | %s' % (f["evidence"]["quote"], src)
            lines.append(line)
        reply = call(CONTRA_PROMPT, "\n".join(lines), CONTRA_SCHEMA, model=model, cache_dir=cache_dir)
        for p in _get(reply, "pairs") or []:
            a, b, conf = _get(p, "a"), _get(p, "b"), _get(p, "confidence")
            if conf < MIN_CONFIDENCE or a == b:
                continue
            if not (1 <= a <= len(batch) and 1 <= b <= len(batch)):
                continue
            ka, kb = batch[a - 1], batch[b - 1]
            if first[ka][1] == first[kb][1]:
                continue
            pair = frozenset((ka, kb))
            if pair in given:
                continue
            given.add(pair)
            out.append([ka, kb])
    return out


# ---------------------------------------------------------------- value judgments

def judge_values(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    if model is None:
        return {}
    fl = _load("fact-ledger", repo_root)
    normalize = fl.normalize
    run_by_id = {r["run_id"]: r for r in ledger.runs}
    order = []
    claims = {}
    for o in ledger.observations:
        r = run_by_id[o["run_id"]]
        if o["fact"]["kind"] != "attribute" or r["content_hash"] != current.get(r["source_id"]):
            continue
        k = o["claim_key"]
        if k not in claims:
            claims[k] = (o, {})
            order.append(k)
        values = claims[k][1]
        v = _vstr(o["fact"].get("value"))
        nv = normalize(v)
        if nv not in values:
            values[nv] = (v, o["fact"]["evidence"]["quote"], r["source_id"])
    cands = [k for k in order if len(claims[k][1]) >= 2]
    if not cands:
        return {}
    if call is None:
        call = _load("llm-client", repo_root).call

    out = {}
    for start in range(0, len(cands), BATCH):
        batch = cands[start:start + BATCH]
        lines = []
        for n, k in enumerate(batch, 1):
            o, values = claims[k]
            f = o["fact"]
            line = '%d. %s "%s": %s |' % (n, f["entity_type"], f["entity_name"], f["attribute"])
            for v, quote, src in values.values():
                line += ' "%s" ("%s", %s);' % (v, quote, src)
            lines.append(line)
        reply = call(JUDGE_PROMPT, "\n".join(lines), JUDGE_SCHEMA, model=model, cache_dir=cache_dir)
        judgments = _get(reply, "judgments")
        if not isinstance(judgments, list):
            judgments = []
        named = set()
        for j in judgments:
            n = _get(j, "n")
            verdict = _get(j, "verdict")
            conf = _get(j, "confidence")
            earlier = n in named
            named.add(n)
            if earlier or not (1 <= n <= len(batch)) or verdict not in VERDICTS or conf < MIN_CONFIDENCE:
                continue
            value = None
            if verdict == "same":
                value = _get(j, "value") or None
            out[batch[n - 1]] = {"verdict": verdict, "value": value}
    return out
