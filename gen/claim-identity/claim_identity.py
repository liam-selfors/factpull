"""Claim identity: durable claim IDs for ledger observations."""

import dataclasses
import hashlib
import importlib.util
import itertools
import json
import os
import re
import sys

FILE = "claims.jsonl"
GROUP_FILE = "groups.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2

_FIELDS = ("observation_id", "claim_id", "claim_key", "rule", "matched")
_GROUP_FIELDS = ("claim_id", "group", "at")
_TOKEN = re.compile(r"[a-z0-9]+")
_DEP_MODULE = "fact_ledger"
_DEP_DIR = os.path.join("gen", "fact-ledger")


class RegistryError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class ClaimIds:
    ids: dict
    keys: dict
    joins: list


# ---------------------------------------------------------------- loading


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(repo_root):
    d = os.path.join(repo_root, _DEP_DIR)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), _DEP_DIR)
    path = os.path.realpath(os.path.join(d, _DEP_MODULE + ".py"))
    mod = sys.modules.get(_DEP_MODULE)
    f = getattr(mod, "__file__", None)
    if f and os.path.realpath(f) == path:
        return mod
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------- matching


def _tok(normalized):
    return frozenset(_TOKEN.findall(normalized)).difference(STOP)


def _sim(na, ta, nb, tb):
    if na == nb:
        return True
    return bool(ta) and bool(tb) and 2 * len(ta & tb) >= len(ta | tb)


def tokens(text):
    norm = _load(".").normalize
    return set(_tok(norm(text)))


def similar(a, b):
    norm = _load(".").normalize
    na, nb = norm(a), norm(b)
    return _sim(na, _tok(na), nb, _tok(nb))


def _number(x):
    return isinstance(x, (int, float))


def _value(v, norm):
    if v is None:
        return None
    s = ("true" if v else "false") if isinstance(v, bool) else str(v)
    return norm(s)


def _features(obs, sources, norm):
    fact = _get(obs, "fact")
    name = norm(_get(fact, "entity_name"))
    target = norm(_get(fact, "target_name"))
    ev = _get(fact, "evidence")
    loc = _get(ev, "location")
    start, end = _get(loc, "start"), _get(loc, "end")
    span = (_get(ev, "source_id"), start, end) if _number(start) and _number(end) else None
    return (
        _get(fact, "kind"),
        norm(_get(fact, "entity_type")),
        sources.get(_get(obs, "run_id")),
        _get(obs, "claim_key"),
        name,
        _tok(name),
        target,
        _tok(target),
        norm(_get(fact, "attribute")) or norm(_get(fact, "relation")),
        _value(_get(fact, "value"), norm),
        span,
    )


def _score_f(f, g):
    if f[:3] != g[:3]:
        return 0
    if f[3] == g[3]:
        return 99
    kind = f[0]
    if not _sim(f[4], f[5], g[4], g[5]):
        return 0
    if kind == "relationship" and not _sim(f[6], f[7], g[6], g[7]):
        return 0
    same_slot = f[8] == g[8]
    same_value = f[9] is not None and f[9] == g[9]
    if kind == "attribute" and not (same_slot or same_value):
        return 0
    a, b = f[10], g[10]
    overlap = a is not None and b is not None and a[0] == b[0] and a[1] < b[2] and b[1] < a[2]
    return 1 + int(overlap) + int(kind == "entity" or same_slot) + int(same_value)


def score(x, y, sources):
    norm = _load(".").normalize
    return _score_f(_features(x, sources, norm), _features(y, sources, norm))


def claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- index


class _Bucket:
    def __init__(self):
        self.names = {}
        self.keys = {}
        self.toks = {}
        self.one = {}
        self.two = {}
        self.pairs = {}

    def add(self, name, toks, key, cid):
        self.keys.setdefault(key, {})[cid] = None
        if name not in self.names:
            self.names[name] = {}
            self.toks[name] = toks
            if len(toks) == 1:
                for t in toks:
                    self.one.setdefault(t, set()).add(name)
            if len(toks) == 2:
                for t in toks:
                    self.two.setdefault(t, set()).add(name)
            for p in itertools.combinations(sorted(toks), 2):
                self.pairs.setdefault(p, set()).add(name)
        self.names[name][cid] = None

    def similar(self, name, toks):
        found = set()
        if name in self.names:
            found.add(name)
        a = len(toks)
        if a <= 2:
            for t in toks:
                found.update(self.one.get(t, ()))
                if a == 1:
                    found.update(self.two.get(t, ()))
        for p in itertools.combinations(sorted(toks), 2):
            found.update(self.pairs.get(p, ()))
        return [m for m in found if _sim(name, toks, m, self.toks[m])]


class _State:
    def __init__(self):
        self.runs = {}
        self.first = {}
        self.sigs = {}
        self.buckets = {}

    def add(self, cid, pos, oid, rid, f):
        self.runs.setdefault(cid, set()).add(rid)
        self.first[cid] = min(self.first.get(cid, pos), pos)
        sigs = self.sigs.setdefault(cid, {})
        old = sigs.get(f)
        if old is None or pos < old[0]:
            sigs[f] = (pos, oid)
        self.buckets.setdefault(f[:3], _Bucket()).add(f[4], f[5], f[3], cid)

    def candidates(self, gf, rid):
        ids = {}
        for f in gf:
            b = self.buckets.get(f[:3])
            if b is None:
                continue
            ids.update(b.keys.get(f[3], {}))
            for m in b.similar(f[4], f[5]):
                ids.update(b.names[m])
        return [c for c in ids if rid not in self.runs[c]]

    def best(self, cid, gf):
        best, matched = 0, None
        for f, (_, oid) in sorted(self.sigs[cid].items(), key=lambda kv: kv[1][0]):
            sc = max(_score_f(g, f) for g in gf)
            if sc > best:
                best, matched = sc, oid
        return best, matched


# ---------------------------------------------------------------- files


def _read(path, fields, what):
    if not os.path.exists(path):
        return [], None
    with open(path, "rb") as fh:
        data = fh.read()
    lines = []
    start = 0
    while start < len(data):
        i = data.find(b"\n", start)
        end = len(data) if i < 0 else i + 1
        lines.append((start, data[start:end]))
        start = end

    def parse(raw):
        try:
            obj = json.loads(raw.decode("utf-8"))
        except ValueError:
            return None
        if isinstance(obj, dict) and all(k in obj for k in fields):
            return obj
        return None

    records = []
    for n, (_, raw) in enumerate(lines[:-1], 1):
        rec = parse(raw)
        if rec is None:
            raise RegistryError(f"cannot read {path} line {n}: {what}")
        records.append(rec)
    cut = None
    if lines:
        off, raw = lines[-1]
        rec = parse(raw) if raw.endswith(b"\n") else None
        if rec is None:
            cut = off
        else:
            records.append(rec)
    return records, cut


def _truncate(path, cut):
    if cut is not None:
        with open(path, "r+b") as fh:
            fh.truncate(cut)


def _read_claims(path):
    records, cut = _read(
        path,
        _FIELDS,
        "not a claim record; restore it from a backup or remove the file "
        "to number the claims afresh",
    )
    seen = set()
    for n, rec in enumerate(records, 1):
        oid = rec["observation_id"]
        if oid in seen:
            raise RegistryError(
                f"cannot read {path} line {n}: observation {oid} is registered twice"
            )
        seen.add(oid)
    _truncate(path, cut)
    return records


def _append(path, records):
    if not records:
        return
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    with open(path, "a", encoding="utf-8", newline="") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())


# ---------------------------------------------------------------- assigning


def assign(ledger, ledger_dir, *, repo_root="."):
    norm = _load(repo_root).normalize
    path = os.path.join(ledger_dir, FILE)
    existing = _read_claims(path)

    sources = {_get(r, "run_id"): _get(r, "source_id") for r in _get(ledger, "runs")}
    obs = []
    for i, o in enumerate(_get(ledger, "observations")):
        obs.append((i, _get(o, "observation_id"), _get(o, "run_id"),
                    _get(o, "claim_key"), _features(o, sources, norm)))
    in_ledger = {item[1] for item in obs}

    assigned = {}
    for rec in existing:
        if rec["observation_id"] in in_ledger:
            assigned[rec["observation_id"]] = rec["claim_id"]

    state = _State()
    pending = {}
    for item in obs:
        i, oid, rid, _, f = item
        if oid in assigned:
            state.add(assigned[oid], i, oid, rid, f)
        else:
            pending.setdefault(rid, []).append(item)

    new = []
    for rid, items in pending.items():
        groups = {}
        for item in items:
            groups.setdefault(item[3], []).append(item)
        glist = list(groups.values())

        cands = []
        for gi, g in enumerate(glist):
            gf = list(dict.fromkeys(item[4] for item in g))
            for cid in state.candidates(gf, rid):
                best, matched = state.best(cid, gf)
                if best >= MIN_SCORE:
                    cands.append((-best, gi, state.first[cid], cid, best, matched))
        cands.sort()

        kept = {}
        used = set()
        for _, gi, _, cid, best, matched in cands:
            if gi not in kept and cid not in used:
                kept[gi] = (cid, "key" if best == 99 else "match", matched)
                used.add(cid)

        result = {}
        for gi, g in enumerate(glist):
            result[g[0][3]] = kept.get(gi, (claim_id(g[0][1]), "new", None))

        for _, oid, _, key, _ in items:
            cid, rule, matched = result[key]
            new.append({"observation_id": oid, "claim_id": cid, "claim_key": key,
                        "rule": rule, "matched": matched})
            assigned[oid] = cid
        for i, oid, _, key, f in items:
            state.add(result[key][0], i, oid, rid, f)

    _append(path, new)

    ids = {item[1]: assigned[item[1]] for item in obs}
    keys = {}
    for _, oid, _, key, _ in obs:
        keys.setdefault(ids[oid], key)
    joins = [r for r in existing + new
             if r["rule"] == "match" and r["observation_id"] in in_ledger]
    return ClaimIds(ids=ids, keys=keys, joins=joins)


# ---------------------------------------------------------------- group names


def name_groups(members, ledger_dir, *, now, repo_root="."):
    path = os.path.join(ledger_dir, FILE)
    claims = _read_claims(path)
    age = {}
    for i, rec in enumerate(claims):
        age.setdefault(rec["claim_id"], i)

    def age_of(c):
        if c not in age:
            raise RegistryError(f"cannot read {path}: claim {c} is not registered")
        return age[c]

    gpath = os.path.join(ledger_dir, GROUP_FILE)
    groups, cut = _read(
        gpath,
        _GROUP_FIELDS,
        "not a group record; restore it from a backup or remove the file "
        "to name the groups afresh",
    )
    _truncate(gpath, cut)
    current = {rec["claim_id"]: rec["group"] for rec in groups}

    def cur(c):
        return current.get(c, c)

    taken = set()
    names = {}
    for m in sorted(members, key=lambda m: min(age_of(c) for c in m)):
        cands = set(m) | {cur(c) for c in m}
        name = min((c for c in cands if c not in taken), key=age_of)
        taken.add(name)
        for c in m:
            names[c] = name

    result = {c: names[c] for m in members for c in m}
    records = [{"claim_id": c, "group": names[c], "at": now}
               for m in members for c in m if names[c] != cur(c)]
    _append(gpath, records)
    return result
