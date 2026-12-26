"""Claim identity: durable claim IDs for ledger observations, kept in an
append-only registry beside the ledger, and durable group names."""

import hashlib
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass

FILE = "claims.jsonl"
GROUP_FILE = "groups.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2

_CLAIM_FIELDS = ("observation_id", "claim_id", "claim_key", "rule", "matched")
_GROUP_FIELDS = ("claim_id", "group", "at")
_CLAIM_BAD = (
    "not a claim record; restore it from a backup or remove the file to "
    "number the claims afresh"
)
_GROUP_BAD = (
    "not a group record; restore it from a backup or remove the file to "
    "name the groups afresh"
)
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(STOP)


class RegistryError(Exception):
    pass


@dataclass(eq=True)
class ClaimIds:
    ids: dict
    keys: dict
    joins: list


# ---------------------------------------------------------------- loading


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(repo_root):
    base = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", "fact-ledger")
    file = os.path.realpath(os.path.join(base, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == file:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _normalize(repo_root):
    return _get(_load(repo_root), "normalize")


# ---------------------------------------------------------------- matching


def _toks(normalized):
    return set(_TOKEN.findall(normalized)) - _STOP


def _jaccard_ok(ta, tb):
    return bool(ta) and bool(tb) and 2 * len(ta & tb) >= len(ta | tb)


def _similar_n(a, b):
    return a == b or _jaccard_ok(_toks(a), _toks(b))


def _value(value, norm):
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return norm(str(value))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _sig(obs, sources, norm):
    fact = _get(obs, "fact")
    kind = _get(fact, "kind")
    attribute = _get(fact, "attribute")
    slot = norm(attribute if attribute is not None else _get(fact, "relation"))
    span = None
    ev = _get(fact, "evidence")
    loc = _get(ev, "location") if ev is not None else None
    if loc is not None:
        start, end = _get(loc, "start"), _get(loc, "end")
        if _num(start) and _num(end):
            span = (_get(ev, "source_id"), start, end)
    return (
        kind,
        norm(_get(fact, "entity_type")),
        sources[_get(obs, "run_id")],
        _get(obs, "claim_key"),
        norm(_get(fact, "entity_name")),
        norm(_get(fact, "target_name")),
        slot,
        _value(_get(fact, "value"), norm),
        span,
    )


def _score(x, y, sim):
    if x[0] != y[0] or x[1] != y[1] or x[2] != y[2]:
        return 0
    if x[3] == y[3]:
        return 99
    if not sim(x[4], y[4]):
        return 0
    kind = x[0]
    if kind == "relationship" and not sim(x[5], y[5]):
        return 0
    same_slot = x[6] == y[6]
    same_value = x[7] is not None and x[7] == y[7]
    if kind == "attribute" and not (same_slot or same_value):
        return 0
    sx, sy = x[8], y[8]
    overlap = (
        sx is not None
        and sy is not None
        and sx[0] == sy[0]
        and sx[1] < sy[2]
        and sy[1] < sx[2]
    )
    return 1 + int(overlap) + int(kind == "entity" or same_slot) + int(same_value)


def tokens(text):
    return _toks(_normalize(os.getcwd())(text))


def similar(a, b):
    norm = _normalize(os.getcwd())
    return _similar_n(norm(a), norm(b))


def score(x, y, sources):
    norm = _normalize(os.getcwd())
    return _score(_sig(x, sources, norm), _sig(y, sources, norm), _similar_n)


def claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


class _Matcher:
    def __init__(self):
        self.tok = {}
        self.sim_cache = {}
        self.buckets = {}
        self.sigs = {}
        self.runs = {}
        self.first = {}

    def tokens(self, name):
        t = self.tok.get(name)
        if t is None:
            t = self.tok[name] = frozenset(_toks(name))
        return t

    def similar(self, a, b):
        if a == b:
            return True
        k = (a, b)
        r = self.sim_cache.get(k)
        if r is None:
            r = self.sim_cache[k] = _jaccard_ok(self.tokens(a), self.tokens(b))
        return r

    def add(self, cid, sig, pos, run):
        sigs = self.sigs.setdefault(cid, {})
        if sig not in sigs or pos < sigs[sig]:
            sigs[sig] = pos
        self.runs.setdefault(cid, set()).add(run)
        if cid not in self.first or pos < self.first[cid]:
            self.first[cid] = pos
        by_name, tok_index = self.buckets.setdefault(sig[:3], ({}, {}))
        name = sig[4]
        ids = by_name.get(name)
        if ids is None:
            ids = by_name[name] = set()
            toks = self.tokens(name)
            for t in toks:
                tok_index.setdefault((t, len(toks)), set()).add(name)
        ids.add(cid)

    def candidates(self, sig):
        bucket = self.buckets.get(sig[:3])
        if bucket is None:
            return set()
        by_name, tok_index = bucket
        name = sig[4]
        names = {name} if name in by_name else set()
        toks = self.tokens(name)
        a = len(toks)
        if a:
            for b in range((a + 1) // 2, 2 * a + 1):
                need = -(-(a + b) // 3)
                posts = sorted((tok_index.get((t, b), ()) for t in toks), key=len)
                for p in posts[: a - need + 1]:
                    names.update(p)
        result = set()
        for n in names:
            if self.similar(name, n):
                result |= by_name[n]
        return result


# ---------------------------------------------------------------- registry


def _parse(chunk, fields):
    try:
        rec = json.loads(chunk.decode("utf-8"))
    except ValueError:
        return None
    if isinstance(rec, dict) and all(f in rec for f in fields):
        return rec
    return None


def _read(path, fields, bad):
    """Return (records, cut): cut is the offset to truncate to, or None."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return [], None
    parts = data.split(b"\n")
    entries = []
    offset = 0
    for chunk in parts[:-1]:
        entries.append((offset, chunk, True))
        offset += len(chunk) + 1
    if parts[-1]:
        entries.append((offset, parts[-1], False))
    records = []
    cut = None
    last = len(entries) - 1
    for n, (start, chunk, has_nl) in enumerate(entries):
        rec = _parse(chunk, fields) if has_nl else None
        if rec is None:
            if n != last:
                raise RegistryError(f"cannot read {path} line {n + 1}: {bad}")
            cut = start
        else:
            records.append(rec)
    return records, cut


def _read_claims(path):
    records, cut = _read(path, _CLAIM_FIELDS, _CLAIM_BAD)
    seen = set()
    for n, rec in enumerate(records, 1):
        oid = rec["observation_id"]
        if oid in seen:
            raise RegistryError(
                f"cannot read {path} line {n}: observation {oid} is registered twice"
            )
        seen.add(oid)
    return records, cut


def _truncate(path, cut):
    with open(path, "r+b") as f:
        f.truncate(cut)
        f.flush()
        os.fsync(f.fileno())


def _append(path, records):
    if not records:
        return
    text = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records
    )
    with open(path, "ab") as f:
        f.write(text.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


# ---------------------------------------------------------------- assigning


def assign(ledger, ledger_dir, *, repo_root="."):
    norm = _normalize(repo_root)
    path = os.path.join(ledger_dir, FILE)
    registry, cut = _read_claims(path)
    if cut is not None:
        _truncate(path, cut)

    observations = list(_get(ledger, "observations"))
    sources = {_get(r, "run_id"): _get(r, "source_id") for r in _get(ledger, "runs")}
    obs_ids = [_get(o, "observation_id") for o in observations]
    run_of = [_get(o, "run_id") for o in observations]
    key_of = [_get(o, "claim_key") for o in observations]
    pos = {oid: i for i, oid in enumerate(obs_ids)}
    sigs = [_sig(o, sources, norm) for o in observations]

    m = _Matcher()
    ids = {}
    for rec in registry:
        i = pos.get(rec["observation_id"])
        if i is None:
            continue
        ids[obs_ids[i]] = rec["claim_id"]
        m.add(rec["claim_id"], sigs[i], i, run_of[i])

    pending = {}
    for i, oid in enumerate(obs_ids):
        if oid not in ids:
            pending.setdefault(run_of[i], []).append(i)

    new_records = []
    for run, members_of_run in pending.items():
        groups = {}
        for i in members_of_run:
            groups.setdefault(key_of[i], []).append(i)
        glist = list(groups.values())

        cands = []
        for gi, members in enumerate(glist):
            gsigs = {sigs[i] for i in members}
            cids = set()
            for s in gsigs:
                cids |= m.candidates(s)
            for cid in cids:
                if run in m.runs[cid]:
                    continue
                best, mpos = 0, None
                for s in gsigs:
                    for t, p in m.sigs[cid].items():
                        sc = _score(s, t, m.similar)
                        if sc > best or (sc == best > 0 and p < mpos):
                            best, mpos = sc, p
                if best >= MIN_SCORE:
                    cands.append((-best, gi, m.first[cid], cid, mpos))
        cands.sort()

        kept = {}
        kept_ids = set()
        for neg, gi, _, cid, mpos in cands:
            if gi in kept or cid in kept_ids:
                continue
            kept[gi] = (cid, "key" if neg == -99 else "match", obs_ids[mpos])
            kept_ids.add(cid)

        assigned = {}
        for gi, members in enumerate(glist):
            if gi in kept:
                choice = kept[gi]
            else:
                choice = (claim_id(obs_ids[members[0]]), "new", None)
            for i in members:
                assigned[i] = choice

        for i in members_of_run:
            cid, rule, matched = assigned[i]
            new_records.append({
                "observation_id": obs_ids[i],
                "claim_id": cid,
                "claim_key": key_of[i],
                "rule": rule,
                "matched": matched,
            })
            ids[obs_ids[i]] = cid
            m.add(cid, sigs[i], i, run)

    _append(path, new_records)

    out_ids = {}
    keys = {}
    for i, oid in enumerate(obs_ids):
        cid = ids[oid]
        out_ids[oid] = cid
        keys.setdefault(cid, key_of[i])
    joins = [
        r for r in registry + new_records
        if r["rule"] == "match" and r["observation_id"] in pos
    ]
    return ClaimIds(ids=out_ids, keys=keys, joins=joins)


# ---------------------------------------------------------------- group names


def name_groups(members, ledger_dir, *, now, repo_root="."):
    seen = set()
    for group in members:
        for cid in group:
            if cid in seen:
                raise ValueError(f"claim {cid} is in two groups")
            seen.add(cid)

    path = os.path.join(ledger_dir, FILE)
    registry, _ = _read_claims(path)
    age = {}
    for n, rec in enumerate(registry):
        age.setdefault(rec["claim_id"], n)

    def age_of(cid):
        if cid not in age:
            raise RegistryError(f"cannot read {path}: claim {cid} is not registered")
        return age[cid]

    oldest = [min(age_of(c) for c in group) for group in members]

    gpath = os.path.join(ledger_dir, GROUP_FILE)
    grecs, cut = _read(gpath, _GROUP_FIELDS, _GROUP_BAD)
    if cut is not None:
        _truncate(gpath, cut)
    current = {}
    for rec in grecs:
        current[rec["claim_id"]] = rec["group"]

    order = sorted(range(len(members)), key=lambda k: oldest[k])
    taken = set()
    names = {}
    for k in order:
        group = members[k]
        cands = set(group) | {current.get(c, c) for c in group}
        name = min(cands - taken, key=age_of)
        taken.add(name)
        for c in group:
            names[c] = name

    result = {}
    records = []
    for group in members:
        for c in group:
            result[c] = names[c]
            if names[c] != current.get(c, c):
                records.append({"claim_id": c, "group": names[c], "at": now})
    _append(gpath, records)
    return result
