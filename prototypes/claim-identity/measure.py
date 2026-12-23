"""Measure claim identity stability on saved `factpull eval` runs (D9).

Prototype only, not part of Factpull. Usage:

    python measure.py <eval work dir> [case ...]

where <eval work dir> holds <case>/run-<n>/ workspaces from `factpull eval`
(each with .factpull/ledger/ and factpull.duckdb). No model is called: it
only re-reads the ledgers and databases the runs left behind.

It compares two identities for a claim:

- names: today's `claim_key` (kind, entity type, normalized names, slot);
- durable: an ID given when a claim is first seen and kept by a later
  pass or run whose claim matches it (see D9), one to one, never merging
  two claims of the same pass or run.
"""

from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

STOP = {"the", "a", "an", "of", "and", "to", "for", "with"}


def norm(text):
    return re.sub(r"\s+", " ", (text or "").casefold()).strip()


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", norm(text))) - STOP


def similar(a, b):
    if a == b:
        return True
    ta, tb = tokens(a), tokens(b)
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.5


def features(obs):
    fact = obs["fact"]
    ev = fact.get("evidence") or {}
    loc = ev.get("location") or {}
    value = fact.get("value")
    return {
        "key": obs["claim_key"],
        "kind": fact["kind"],
        "type": norm(fact.get("entity_type")),
        "name": norm(fact.get("entity_name")),
        "slot": norm(fact.get("attribute") or fact.get("relation")),
        "target": norm(fact.get("target_name")),
        "value": None if value is None else norm(str(value)),
        "source": ev.get("source_id"),
        "start": loc.get("start"),
        "end": loc.get("end"),
    }


def overlaps(x, y):
    return (x["source"] == y["source"] and None not in (x["start"], y["start"], x["end"], y["end"])
            and x["start"] < y["end"] and y["start"] < x["end"])


def score(x, reps, mode):
    """How strongly claim x matches an ID whose earlier members are reps."""
    best = 0
    for y in reps:
        if x["kind"] != y["kind"] or x["type"] != y["type"]:
            continue
        if x["key"] == y["key"]:
            return 99
        if mode == "names" or not similar(x["name"], y["name"]):
            continue
        if x["kind"] == "relationship" and not similar(x["target"], y["target"]):
            continue
        s = 1
        s += overlaps(x, y)
        s += x["kind"] == "entity" or x["slot"] == y["slot"]
        s += x["value"] is not None and x["value"] == y["value"]
        best = max(best, s)
    return best


def assign(groups, mode):
    """Give IDs to the claims of each group (a pass or a run), in order."""
    ids, maps = [], []
    for g, obs in enumerate(groups):
        claims = collections.defaultdict(list)
        for x in obs:
            claims[x["key"]].append(x)
        cands = []
        for key, xs in claims.items():
            for i, (reps, seen) in enumerate(ids):
                if g not in seen:
                    s = max(score(x, reps, mode) for x in xs)
                    if s >= 2:
                        cands.append((s, key, i))
        cands.sort(reverse=True)
        taken_keys, taken_ids, chosen = set(), set(), {}
        for s, key, i in cands:
            if key not in taken_keys and i not in taken_ids:
                taken_keys.add(key)
                taken_ids.add(i)
                chosen[key] = i
        mapping = {}
        for key, xs in claims.items():
            if key in chosen:
                i = chosen[key]
                ids[i][0].extend(xs)
                ids[i][1].add(g)
            else:
                ids.append((list(xs), {g}))
                i = len(ids) - 1
            mapping[key] = i
        maps.append(mapping)
    return ids, maps


def jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv):
    work = Path(argv[1])
    cases = argv[2:] or sorted(p.name for p in work.iterdir() if p.is_dir())
    for case in cases:
        runs = sorted(p for p in (work / case).glob("run-*") if (p / ".factpull/ledger/observations.jsonl").exists())
        if len(runs) < 2:
            print(f"{case}: fewer than two runs with a ledger, skipped")
            continue
        print(f"== {case} ({len(runs)} runs)")
        obs = [jsonl(r / ".factpull/ledger/observations.jsonl") for r in runs]
        for mode in ("names", "durable"):
            ids, maps = assign([[features(o) for o in run] for run in obs], mode)
            n = len(ids)
            every = sum(1 for _, seen in ids if len(seen) == len(runs))
            churn = []
            for a in range(len(runs) - 1):
                new = sum(1 for _, s in ids if a + 1 in s and a not in s)
                gone = sum(1 for _, s in ids if a in s and a + 1 not in s)
                churn.append(new + gone)
            single = []
            for r, run in zip(runs, obs):
                meta = {m["run_id"]: m for m in jsonl(r / ".factpull/ledger/runs.jsonl")}
                by_source = collections.defaultdict(lambda: collections.defaultdict(list))
                for o in run:
                    m = meta[o["run_id"]]
                    by_source[m["source_id"]][m["pass_no"]].append(features(o))
                count = 0
                for passes in by_source.values():
                    if len(passes) > 1:
                        pids, _ = assign([passes[k] for k in sorted(passes)], mode)
                        count += sum(1 for _, s in pids if len(s) < len(passes))
                single.append(count)
            flags = flag_sets(runs, maps)
            union = set().union(*flags)
            stable_flags = sum(1 for f in union if all(f in s for s in flags))
            print(f"  {mode:8} claims {n:4}, in every run {every / n:4.0%}, "
                  f"new+gone between runs {churn}, seen in one pass only {single}, "
                  f"disagreement flags {len(union)} (in every run {stable_flags})")


def flag_sets(runs, maps):
    try:
        import duckdb
    except ImportError:
        return [set()]
    out = []
    for r, mapping in zip(runs, maps):
        con = duckdb.connect(str(r / "factpull.duckdb"), read_only=True)
        rows = con.execute("select kind, claim_key from discrepancy where kind <> 'unstable'").fetchall()
        out.append({(kind,) + tuple(str(mapping.get(p, p)) for p in key.split("||")) for kind, key in rows})
    return out


if __name__ == "__main__":
    main(sys.argv)
