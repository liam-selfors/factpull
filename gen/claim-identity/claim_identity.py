"""Claim Identity: durable claim IDs for ledger observations."""

import hashlib
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass

FILE = "claims.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2

_FIELDS = ("observation_id", "claim_id", "claim_key", "rule", "matched")
_DEP_SLUG = "fact-ledger"
_DEP_NAME = "fact_ledger"
_MOD = [None]
_WORD = re.compile(r"[a-z0-9]+")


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


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root):
    base = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(base, _DEP_NAME + ".py"))
    existing = sys.modules.get(_DEP_NAME)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_NAME, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def _norm(text):
    mod = _MOD[0]
    if mod is None:
        mod = _MOD[0] = _load(os.getcwd())
    return mod.normalize(text)


def _tok(normalized):
    return frozenset(w for w in _WORD.findall(normalized) if w not in STOP)


def _sim(na, ta, nb, tb):
    if na == nb:
        return True
    if ta and tb:
        return 2 * len(ta & tb) >= len(ta | tb)
    return False


def tokens(text):
    return set(_tok(_norm(text)))


def similar(a, b):
    na = _norm(a)
    nb = _norm(b)
    return _sim(na, _tok(na), nb, _tok(nb))


def claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _value(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return _norm(str(v))


# feature tuple indices
_KIND, _ETYPE, _SRC, _CKEY, _NAME, _NTOK, _TGT, _TTOK, _SLOT, _VAL, _SPAN = range(11)


def _features(obs, sources):
    fact = _g(obs, "fact") or {}
    name = _norm(fact.get("entity_name"))
    target = _norm(fact.get("target_name"))
    attribute = fact.get("attribute")
    slot = _norm(attribute if attribute is not None else fact.get("relation"))
    evidence = fact.get("evidence") or {}
    location = evidence.get("location") or {}
    start = location.get("start")
    end = location.get("end")
    span = None
    if _is_num(start) and _is_num(end):
        span = (evidence.get("source_id"), start, end)
    return (
        fact.get("kind"),
        _norm(fact.get("entity_type")),
        sources.get(_g(obs, "run_id")),
        _g(obs, "claim_key"),
        name,
        _tok(name),
        target,
        _tok(target),
        slot,
        _value(fact.get("value")),
        span,
    )


def _score_f(a, b):
    kind = a[_KIND]
    if kind != b[_KIND] or a[_ETYPE] != b[_ETYPE] or a[_SRC] != b[_SRC]:
        return 0
    if a[_CKEY] == b[_CKEY]:
        return 99
    if not _sim(a[_NAME], a[_NTOK], b[_NAME], b[_NTOK]):
        return 0
    if kind == "relationship" and not _sim(a[_TGT], a[_TTOK], b[_TGT], b[_TTOK]):
        return 0
    slot_same = a[_SLOT] == b[_SLOT]
    val_same = a[_VAL] is not None and a[_VAL] == b[_VAL]
    if kind == "attribute" and not (slot_same or val_same):
        return 0
    result = 1
    sa = a[_SPAN]
    sb = b[_SPAN]
    if sa is not None and sb is not None and sa[0] == sb[0] and sa[1] < sb[2] and sb[1] < sa[2]:
        result += 1
    if kind == "entity" or slot_same:
        result += 1
    if val_same:
        result += 1
    return result


def score(x, y, sources):
    return _score_f(_features(x, sources), _features(y, sources))


def _parse(line):
    try:
        obj = json.loads(line.decode("utf-8"))
    except ValueError:
        return None
    if isinstance(obj, dict) and all(f in obj for f in _FIELDS):
        return obj
    return None


def _read_registry(path):
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        data = f.read()
    lines = []
    pos = 0
    while pos < len(data):
        nl = data.find(b"\n", pos)
        if nl == -1:
            lines.append((pos, None))
            pos = len(data)
        else:
            lines.append((pos, _parse(data[pos:nl])))
            pos = nl + 1
    truncate_at = None
    if lines and lines[-1][1] is None:
        truncate_at = lines[-1][0]
        lines = lines[:-1]
    records = []
    seen = set()
    for i, (_, rec) in enumerate(lines):
        if rec is None:
            raise RegistryError(
                "cannot read %s line %d: not a claim record; restore it from a backup "
                "or remove the file to number the claims afresh" % (path, i + 1)
            )
        oid = rec["observation_id"]
        if oid in seen:
            raise RegistryError(
                "cannot read %s line %d: observation %s is registered twice" % (path, i + 1, oid)
            )
        seen.add(oid)
        records.append(rec)
    if truncate_at is not None:
        with open(path, "r+b") as f:
            f.truncate(truncate_at)
    return records


def assign(ledger, ledger_dir, *, repo_root=os.getcwd()):
    _MOD[0] = _load(repo_root)
    sources = {_g(r, "run_id"): _g(r, "source_id") for r in (_g(ledger, "runs") or [])}
    observations = _g(ledger, "observations") or []
    path = os.path.join(ledger_dir, FILE)
    records = _read_registry(path)
    registered = {r["observation_id"]: r for r in records}

    entries = []
    for pos, obs in enumerate(observations):
        entries.append((pos, _g(obs, "observation_id"), _g(obs, "run_id"),
                        _g(obs, "claim_key"), _features(obs, sources)))
    ledger_ids = {e[1] for e in entries}

    ids = {}
    claims = {}
    idx = {}

    def add(cid, entry):
        pos, oid, run, _, feat = entry
        c = claims.get(cid)
        if c is None:
            c = claims[cid] = {"runs": set(), "feats": {}, "first": pos}
        c["runs"].add(run)
        if pos < c["first"]:
            c["first"] = pos
        prev = c["feats"].get(feat)
        if prev is None or pos < prev[0]:
            c["feats"][feat] = (pos, oid)
        bucket = (feat[_KIND], feat[_ETYPE], feat[_SRC])
        idx.setdefault((bucket, "n", feat[_NAME]), set()).add(cid)
        idx.setdefault((bucket, "k", feat[_CKEY]), set()).add(cid)
        for t in feat[_NTOK]:
            idx.setdefault((bucket, "t", t), set()).add(cid)

    pending_runs = {}
    for entry in entries:
        oid = entry[1]
        if oid in registered:
            cid = registered[oid]["claim_id"]
            ids[oid] = cid
            add(cid, entry)
        else:
            pending_runs.setdefault(entry[2], []).append(entry)

    new_records = []
    empty = set()
    for run, run_entries in pending_runs.items():
        groups = {}
        for entry in run_entries:
            groups.setdefault(entry[3], []).append(entry)
        group_list = list(groups.values())
        candidates = []
        for gi, members in enumerate(group_list):
            gfeats = {m[4] for m in members}
            cands = set()
            for f in gfeats:
                bucket = (f[_KIND], f[_ETYPE], f[_SRC])
                cands |= idx.get((bucket, "n", f[_NAME]), empty)
                cands |= idx.get((bucket, "k", f[_CKEY]), empty)
                for t in f[_NTOK]:
                    cands |= idx.get((bucket, "t", t), empty)
            for cid in cands:
                c = claims[cid]
                if run in c["runs"]:
                    continue
                best = 0
                bpos = None
                boid = None
                for cf, (cpos, coid) in c["feats"].items():
                    for gf in gfeats:
                        s = _score_f(gf, cf)
                        if s > best or (s == best and bpos is not None and cpos < bpos):
                            best = s
                            bpos = cpos
                            boid = coid
                if best >= MIN_SCORE:
                    candidates.append((-best, gi, c["first"], cid, best, boid))
        candidates.sort(key=lambda t: (t[0], t[1], t[2]))
        kept = {}
        used = set()
        for _, gi, _, cid, best, boid in candidates:
            if gi in kept or cid in used:
                continue
            kept[gi] = (cid, best, boid)
            used.add(cid)
        decided = {}
        for gi, members in enumerate(group_list):
            if gi in kept:
                cid, best, boid = kept[gi]
                decided[members[0][3]] = (cid, "key" if best == 99 else "match", boid)
            else:
                decided[members[0][3]] = (claim_id(members[0][1]), "new", None)
        for entry in run_entries:
            cid, rule, matched = decided[entry[3]]
            ids[entry[1]] = cid
            new_records.append({
                "observation_id": entry[1],
                "claim_id": cid,
                "claim_key": entry[3],
                "rule": rule,
                "matched": matched,
            })
        for entry in run_entries:
            add(ids[entry[1]], entry)

    if new_records:
        payload = "".join(
            json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in new_records
        ).encode("utf-8")
        with open(path, "ab") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())

    keys = {}
    ordered_ids = {}
    for entry in entries:
        cid = ids[entry[1]]
        ordered_ids[entry[1]] = cid
        keys.setdefault(cid, entry[3])
    joins = [r for r in records + new_records
             if r["rule"] == "match" and r["observation_id"] in ledger_ids]
    return ClaimIds(ids=ordered_ids, keys=keys, joins=joins)
