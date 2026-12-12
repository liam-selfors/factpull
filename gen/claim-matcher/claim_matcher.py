"""Claim Matcher: decides which observations are about the same claim."""

import importlib.util
import os
import sys
from pathlib import Path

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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)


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


def same_span(a: dict, b: dict) -> bool:
    la = a["location"]
    lb = b["location"]
    overlap = min(la["end"], lb["end"]) - max(la["start"], lb["start"])
    shorter = min(la["end"] - la["start"], lb["end"] - lb["start"])
    return overlap > 0 and 2 * overlap >= shorter


def _fmt(value):
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def _name_of(key):
    return key.split("|", 2)[2]


def _source_and_hash(run_by_id, obs):
    run = run_by_id[obs["run_id"]]
    return run["source_id"], run["content_hash"]


def canonicalize(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    events = _get(ledger, "events")
    run_by_id = {r["run_id"]: r for r in runs}

    def ent_key(t, n):
        return fl.claim_key({"kind": "entity", "entity_type": t, "entity_name": n})

    # Step 1: entity aliases from shared evidence
    entity_obs = [o for o in observations if o["fact"]["kind"] == "entity"]
    keys = [ent_key(o["fact"]["entity_type"], o["fact"]["entity_name"]) for o in entity_obs]
    counts = {}
    first = {}
    for i, k in enumerate(keys):
        counts[k] = counts.get(k, 0) + 1
        first.setdefault(k, i)

    parent = {}

    def find(k):
        while parent[k] != k:
            k = parent[k]
        return k

    for i in range(len(entity_obs)):
        a = entity_obs[i]
        fa = a["fact"]
        for j in range(i + 1, len(entity_obs)):
            b = entity_obs[j]
            fb = b["fact"]
            if (
                fa["entity_type"] == fb["entity_type"]
                and keys[i] != keys[j]
                and a["run_id"] != b["run_id"]
                and _source_and_hash(run_by_id, a) == _source_and_hash(run_by_id, b)
                and same_span(fa["evidence"], fb["evidence"])
            ):
                parent.setdefault(keys[i], keys[i])
                parent.setdefault(keys[j], keys[j])
                ri, rj = find(keys[i]), find(keys[j])
                if ri != rj:
                    parent[rj] = ri

    groups = {}
    for k in parent:
        groups.setdefault(find(k), []).append(k)
    alias = {}
    for members in groups.values():
        canonical = min(members, key=lambda k: (-counts[k], first[k]))
        for k in members:
            alias[k] = canonical

    new_obs = []
    for o in observations:
        fact = o["fact"]
        ek = ent_key(fact["entity_type"], fact["entity_name"])
        ek = alias.get(ek, ek)
        new_fact = dict(fact)
        new_fact["entity_name"] = _name_of(ek)
        tk = None
        if fact["kind"] == "relationship":
            tk = ent_key(fact["target_type"], fact["target_name"])
            tk = alias.get(tk, tk)
            new_fact["target_name"] = _name_of(tk)
        new = dict(o)
        new["raw_claim_key"] = o["claim_key"]
        new["entity_key"] = ek
        new["target_key"] = tk
        new["claim_key"] = fl.claim_key(new_fact)
        new_obs.append(new)

    # Step 2: matched attribute claims
    if model is not None:
        firsts = {}
        for o in new_obs:
            if o["fact"]["kind"] != "attribute":
                continue
            source, chash = _source_and_hash(run_by_id, o)
            if chash == current.get(source):
                firsts.setdefault(o["claim_key"], (o, source))
        candidates = list(firsts)
        if len(candidates) >= 2:
            if call is None:
                call = _load("llm-client", repo_root).call
            remap = {}
            for start in range(0, len(candidates), BATCH):
                batch = candidates[start:start + BATCH]
                lines = []
                for n, key in enumerate(batch, 1):
                    o, source = firsts[key]
                    f = o["fact"]
                    lines.append(
                        f'{n}. {f["entity_type"]} "{f["entity_name"]}": {f["attribute"]} = '
                        f'{_fmt(f["value"])} | "{f["evidence"]["quote"]}" | {source}'
                    )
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
                    target = batch[min(members) - 1]
                    for m in members:
                        if batch[m - 1] != target:
                            remap[batch[m - 1]] = target
            for o in new_obs:
                o["claim_key"] = remap.get(o["claim_key"], o["claim_key"])

    return fl.Ledger(runs=runs, observations=new_obs, events=events)


def find_contradictions(ledger, current, *, model, call=None, cache_dir=None, repo_root="."):
    if model is None:
        return []
    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    run_by_id = {r["run_id"]: r for r in runs}

    firsts = {}
    for o in observations:
        f = o["fact"]
        if not (f["kind"] == "attribute"
                or (f["kind"] == "entity" and f["entity_type"] in CONTRA_TYPES)):
            continue
        source, chash = _source_and_hash(run_by_id, o)
        if chash == current.get(source):
            firsts.setdefault(o["claim_key"], (o, source))
    candidates = list(firsts)
    if len(candidates) < 2:
        return []
    if call is None:
        call = _load("llm-client", repo_root).call

    result = []
    seen = set()
    for start in range(0, len(candidates), BATCH):
        batch = candidates[start:start + BATCH]
        lines = []
        for n, key in enumerate(batch, 1):
            o, source = firsts[key]
            f = o["fact"]
            line = f'{n}. {f["entity_type"]} "{f["entity_name"]}"'
            if f["kind"] == "attribute":
                line += f': {f["attribute"]} = {_fmt(f["value"])}'
            line += f' | "{f["evidence"]["quote"]}" | {source}'
            lines.append(line)
        reply = call(CONTRA_PROMPT, "\n".join(lines), CONTRA_SCHEMA,
                     model=model, cache_dir=cache_dir)
        for pair in _get(reply, "pairs"):
            a = _get(pair, "a")
            b = _get(pair, "b")
            if (
                _get(pair, "confidence") >= MIN_CONFIDENCE
                and a != b
                and 1 <= a <= len(batch)
                and 1 <= b <= len(batch)
                and firsts[batch[a - 1]][1] != firsts[batch[b - 1]][1]
            ):
                ka, kb = batch[a - 1], batch[b - 1]
                if (ka, kb) in seen:
                    continue
                seen.add((ka, kb))
                seen.add((kb, ka))
                result.append([ka, kb])
    return result
