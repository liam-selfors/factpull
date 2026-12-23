"""Claim Identity: durable claim IDs for the fact ledger, kept in an append-only registry."""

import hashlib
import importlib.util
import json
import os
import re
import sys
from collections import namedtuple
from dataclasses import dataclass

FILE = "claims.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2

_FIELDS = ("observation_id", "claim_id", "claim_key", "rule", "matched")
_STOP = frozenset(STOP)
_WORD = re.compile(r"[a-z0-9]+")
_BAD = "not a claim record; restore it from a backup or remove the file to number the claims afresh"

_F = namedtuple("_F", "bucket key name ntok tgt ttok slot value span")


class RegistryError(Exception):
    pass


@dataclass(eq=True)
class ClaimIds:
    ids: dict
    keys: dict
    joins: list


def _g(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _load(repo_root):
    base = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(base):
        here = os.path.dirname(os.path.abspath(__file__))
        while os.path.basename(here) != "gen" and os.path.dirname(here) != here:
            here = os.path.dirname(here)
        base = os.path.join(os.path.dirname(here), "gen", "fact-ledger")
    path = os.path.realpath(os.path.join(base, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _tokens(normalized):
    return frozenset(_WORD.findall(normalized)) - _STOP


def _sim(an, at, bn, bt):
    return an == bn or (bool(at and bt) and 2 * len(at & bt) >= len(at | bt))


def _is_number(v):
    return isinstance(v, (int, float))


def _feat(obs, sources, norm):
    fact = _g(obs, "fact")
    name = norm(_g(fact, "entity_name"))
    tgt = norm(_g(fact, "target_name"))
    attribute = _g(fact, "attribute")
    value = _g(fact, "value")
    if value is not None:
        value = ("true" if value else "false") if isinstance(value, bool) else norm(str(value))
    ev = _g(fact, "evidence")
    loc = _g(ev, "location")
    start, end = _g(loc, "start"), _g(loc, "end")
    span = (_g(ev, "source_id"), start, end) if _is_number(start) and _is_number(end) else None
    return _F(
        (_g(fact, "kind"), norm(_g(fact, "entity_type")), sources[_g(obs, "run_id")]),
        _g(obs, "claim_key"),
        name,
        _tokens(name),
        tgt,
        _tokens(tgt),
        norm(attribute if attribute is not None else _g(fact, "relation")),
        value,
        span,
    )


def _score_f(fx, fy):
    if fx.bucket != fy.bucket:
        return 0
    if fx.key == fy.key:
        return 99
    kind = fx.bucket[0]
    if not _sim(fx.name, fx.ntok, fy.name, fy.ntok):
        return 0
    if kind == "relationship" and not _sim(fx.tgt, fx.ttok, fy.tgt, fy.ttok):
        return 0
    slot = fx.slot == fy.slot
    value = fx.value is not None and fx.value == fy.value
    if kind == "attribute" and not (slot or value):
        return 0
    overlap = (
        fx.span is not None
        and fy.span is not None
        and fx.span[0] == fy.span[0]
        and fx.span[1] < fy.span[2]
        and fy.span[1] < fx.span[2]
    )
    return 1 + int(overlap) + int(kind == "entity" or slot) + int(value)


def tokens(text):
    return set(_tokens(_load(".").normalize(text)))


def similar(a, b):
    norm = _load(".").normalize
    an, bn = norm(a), norm(b)
    return _sim(an, _tokens(an), bn, _tokens(bn))


def score(x, y, sources):
    norm = _load(".").normalize
    return _score_f(_feat(x, sources, norm), _feat(y, sources, norm))


def claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def _parse(raw):
    try:
        obj = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    if isinstance(obj, dict) and all(k in obj for k in _FIELDS):
        return obj
    return None


def _read_registry(path, run_by_oid, run_members):
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        data = f.read()
    lines = []
    start = 0
    while start < len(data):
        end = data.find(b"\n", start) + 1 or len(data)
        lines.append((start, end))
        start = end
    keep = len(data)
    if lines:
        s, e = lines[-1]
        if data[e - 1:e] != b"\n" or _parse(data[s:e]) is None:
            keep = s
            lines.pop()
    records = []
    seen = set()
    for n, (s, e) in enumerate(lines, 1):
        rec = _parse(data[s:e])
        if rec is None:
            raise RegistryError(f"cannot read {path} line {n}: {_BAD}")
        oid = rec["observation_id"]
        if oid in seen:
            raise RegistryError(f"cannot read {path} line {n}: observation {oid} is registered twice")
        seen.add(oid)
        records.append((rec, e))
    if records:
        run = run_by_oid.get(records[-1][0]["observation_id"])
        if any(o not in seen for o in run_members.get(run, ())):
            while records and run_by_oid.get(records[-1][0]["observation_id"]) == run:
                records.pop()
            keep = records[-1][1] if records else 0
    if keep < len(data):
        with open(path, "r+b") as f:
            f.truncate(keep)
    return [rec for rec, _ in records]


def _similar_names(fx, post, toks):
    found = {fx.name}
    a = len(fx.ntok)
    order = sorted(fx.ntok, key=lambda t: (sum(len(v) for v in post.get(t, {}).values()), t))
    for j, t in enumerate(order):
        for b, group in post.get(t, {}).items():
            if (a + 1) // 2 <= b <= 2 * a - 3 * j:
                for n in group:
                    if 2 * len(fx.ntok & toks[n]) >= len(fx.ntok | toks[n]):
                        found.add(n)
    return found


def _best(fx, by_slot, by_value):
    if fx.bucket[0] == "attribute":
        groups = (by_slot.get(fx.slot, {}), by_value.get(fx.value, {}))
    else:
        groups = by_slot.values()
    return max(((_score_f(fx, fy), -j) for g in groups for fy, j in g.items()), default=(0, 0))


def assign(ledger, ledger_dir, *, repo_root="."):
    norm = _load(repo_root).normalize
    runs = _g(ledger, "runs")
    observations = _g(ledger, "observations")
    sources = {_g(r, "run_id"): _g(r, "source_id") for r in runs}
    oids = [_g(o, "observation_id") for o in observations]
    run_of = [_g(o, "run_id") for o in observations]
    keys_of = [_g(o, "claim_key") for o in observations]
    pos = {oid: i for i, oid in enumerate(oids)}
    run_by_oid = dict(zip(oids, run_of))
    run_members = {}
    for oid, run in zip(oids, run_of):
        run_members.setdefault(run, []).append(oid)

    path = os.path.join(ledger_dir, FILE)
    assigned = {}
    joins = []
    for rec in _read_registry(path, run_by_oid, run_members):
        if rec["observation_id"] in pos:
            assigned[rec["observation_id"]] = rec["claim_id"]
            if rec["rule"] == "match":
                joins.append(rec)

    feats = [_feat(o, sources, norm) for o in observations]
    index = {}
    cid_runs = {}
    cid_first = {}
    key_first = {}

    def add(cid, i):
        f = feats[i]
        cid_runs.setdefault(cid, set()).add(run_of[i])
        cid_first[cid] = min(cid_first.get(cid, i), i)
        key_first[(cid, f.key)] = min(key_first.get((cid, f.key), i), i)
        names, post, toks = index.setdefault(f.bucket, ({}, {}, {}))
        if f.name not in names:
            names[f.name] = {}
            toks[f.name] = f.ntok
            for t in f.ntok:
                post.setdefault(t, {}).setdefault(len(f.ntok), set()).add(f.name)
        by_slot, by_value = names[f.name].setdefault(cid, ({}, {}))
        d = by_slot.setdefault(f.slot, {})
        d[f] = min(d.get(f, i), i)
        if f.value is not None:
            d = by_value.setdefault(f.value, {})
            d[f] = min(d.get(f, i), i)

    for oid, cid in assigned.items():
        add(cid, pos[oid])

    pending = {}
    for i, oid in enumerate(oids):
        if oid not in assigned:
            pending.setdefault(run_of[i], []).append(i)

    new_records = []
    for run, idxs in pending.items():
        groups = {}
        for i in idxs:
            groups.setdefault(keys_of[i], []).append(i)
        glist = list(groups.values())
        best = {}
        for gi, members in enumerate(glist):
            for i in members:
                fx = feats[i]
                names, post, toks = index.get(fx.bucket, ({}, {}, {}))
                for name in _similar_names(fx, post, toks):
                    for cid, (by_slot, by_value) in names.get(name, {}).items():
                        if run in cid_runs[cid]:
                            continue
                        kf = key_first.get((cid, fx.key))
                        cand = (99, -kf) if kf is not None else _best(fx, by_slot, by_value)
                        if cand[0] >= MIN_SCORE:
                            best[(gi, cid)] = max(best.get((gi, cid), (0, 0)), cand)
        order = sorted((-s, gi, cid_first[cid], cid, -nj) for (gi, cid), (s, nj) in best.items())
        chosen = {}
        taken = set()
        for ns, gi, _, cid, j in order:
            if gi not in chosen and cid not in taken:
                chosen[gi] = (cid, -ns, j)
                taken.add(cid)
        by_index = {}
        for gi, members in enumerate(glist):
            if gi in chosen:
                cid, s, j = chosen[gi]
                rule = "key" if s == 99 else "match"
                matched = oids[j]
            else:
                cid, rule, matched = claim_id(oids[members[0]]), "new", None
            for i in members:
                by_index[i] = {
                    "observation_id": oids[i],
                    "claim_id": cid,
                    "claim_key": keys_of[i],
                    "rule": rule,
                    "matched": matched,
                }
        for i in idxs:
            rec = by_index[i]
            new_records.append(rec)
            assigned[oids[i]] = rec["claim_id"]
            if rec["rule"] == "match":
                joins.append(rec)
            add(rec["claim_id"], i)

    if new_records:
        data = "".join(
            json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in new_records
        ).encode("utf-8")
        with open(path, "ab") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())

    ids = {oid: assigned[oid] for oid in oids}
    keys = {}
    for oid, key in zip(oids, keys_of):
        keys.setdefault(ids[oid], key)
    return ClaimIds(ids, keys, joins)
