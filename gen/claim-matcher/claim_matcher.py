"""Claim Matcher: decides which observations are about the same claim."""

import importlib.util
import os
import sys
from pathlib import Path

BATCH = 300
MIN_CONFIDENCE = 0.7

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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    if not base.is_dir():
        tool_root = next(p for p in Path(__file__).resolve().parents if p.name == "gen").parent
        base = tool_root / "gen" / slug
    path = (base / (name + ".py")).resolve()
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def same_span(a, b):
    la, lb = a["location"], b["location"]
    overlap = min(la["end"], lb["end"]) - max(la["start"], lb["start"])
    shorter = min(la["end"] - la["start"], lb["end"] - lb["start"])
    return overlap > 0 and 2 * overlap >= shorter


def _value_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def canonicalize(ledger, current, *, model, call=None, cache_dir=None, repo_root=os.curdir):
    fl = _load("fact-ledger", repo_root)
    claim_key = fl.claim_key

    runs = _get(ledger, "runs")
    events = _get(ledger, "events")
    observations = _get(ledger, "observations")
    run_by_id = {r["run_id"]: r for r in runs}

    def ekey(t, n):
        return claim_key({"kind": "entity", "entity_type": t, "entity_name": n})

    # Step 1: entity aliases from shared evidence.
    ents = []
    counts = {}
    first = {}
    for i, obs in enumerate(observations):
        fact = obs["fact"]
        if fact["kind"] == "entity":
            k = ekey(fact["entity_type"], fact["entity_name"])
            run = run_by_id[obs["run_id"]]
            ents.append((k, fact, obs["run_id"], run["source_id"], run["content_hash"]))
            counts[k] = counts.get(k, 0) + 1
            first.setdefault(k, i)

    parent = {}

    def find(k):
        while parent.get(k, k) != k:
            k = parent[k]
        return k

    for i in range(len(ents)):
        ki, fi, ri, si, hi = ents[i]
        for j in range(i + 1, len(ents)):
            kj, fj, rj, sj, hj = ents[j]
            if (fi["entity_type"] == fj["entity_type"] and ki != kj and ri != rj
                    and si == sj and hi == hj and same_span(fi["evidence"], fj["evidence"])):
                a, b = find(ki), find(kj)
                if a != b:
                    parent[a] = b

    groups = {}
    for k in parent:
        groups.setdefault(find(k), []).append(k)
    for r in list(groups):
        groups[r].append(r) if r not in groups[r] else None
    canon = {}
    for members in groups.values():
        best = max(members, key=lambda m: (counts[m], -first[m]))
        for m in members:
            canon[m] = best

    def canonical_entity(t, n):
        k = ekey(t, n)
        return canon.get(k, k)

    def name_of(key, t):
        return key[len("entity|" + t + "|"):]

    result = []
    for obs in observations:
        fact = obs["fact"]
        new = dict(obs)
        new["raw_claim_key"] = obs["claim_key"]
        ent = canonical_entity(fact["entity_type"], fact["entity_name"])
        f = dict(fact)
        f["entity_name"] = name_of(ent, fact["entity_type"])
        target = None
        if fact["kind"] == "relationship":
            target = canonical_entity(fact["target_type"], fact["target_name"])
            f["target_name"] = name_of(target, fact["target_type"])
        new["entity_key"] = ent
        new["target_key"] = target
        new["claim_key"] = claim_key(f)
        result.append(new)

    # Step 2: matched attribute claims.
    if model is not None:
        candidates = []
        first_obs = {}
        for new in result:
            fact = new["fact"]
            run = run_by_id[new["run_id"]]
            if fact["kind"] == "attribute" and run["content_hash"] == current.get(run["source_id"]):
                if new["claim_key"] not in first_obs:
                    first_obs[new["claim_key"]] = (new, run["source_id"])
                    candidates.append(new["claim_key"])
        if len(candidates) >= 2:
            if call is None:
                call = _load("llm-client", repo_root).call
            remap = {}
            for start in range(0, len(candidates), BATCH):
                batch = candidates[start:start + BATCH]
                lines = []
                for n, key in enumerate(batch, 1):
                    obs, source = first_obs[key]
                    fact = obs["fact"]
                    lines.append('%d. %s "%s": %s = %s | "%s" | %s' % (
                        n, fact["entity_type"], fact["entity_name"], fact["attribute"],
                        _value_text(fact["value"]), fact["evidence"]["quote"], source))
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
                    leader = batch[min(members) - 1]
                    for m in members:
                        if batch[m - 1] != leader:
                            remap[batch[m - 1]] = leader
            for new in result:
                new["claim_key"] = remap.get(new["claim_key"], new["claim_key"])

    return fl.Ledger(runs=runs, observations=result, events=events)
