"""Claim Identity: durable claim IDs for the observations of a fact ledger."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import sys

FILE = "claims.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2

_FIELDS = ("observation_id", "claim_id", "claim_key", "rule", "matched")
_STOP = frozenset(STOP)
_DEP_SLUG = "fact-ledger"
_DEP_NAME = "fact_ledger"


class RegistryError(Exception):
    """A registry line that is not a claim record, or a repeated observation."""


@dataclasses.dataclass(eq=True)
class ClaimIds:
    ids: dict
    keys: dict
    joins: list


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(repo_root):
    base = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(base):
        root = _tool_root()
        if root is not None:
            base = os.path.join(root, "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(base, _DEP_NAME + ".py"))
    mod = sys.modules.get(_DEP_NAME)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(_DEP_NAME, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def _tokens(normalized):
    return set(re.findall(r"[a-z0-9]+", normalized)) - _STOP


def _similar(na, ta, nb, tb):
    if na == nb:
        return True
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.5


def _number(value):
    return isinstance(value, (int, float))


class _Obs:
    __slots__ = ("kind", "etype", "source", "key", "name", "ntok",
                 "target", "ttok", "slot", "value", "span")

    def __init__(self, obs, sources, norm):
        fact = _get(obs, "fact")
        self.kind = _get(fact, "kind")
        self.etype = norm(_get(fact, "entity_type"))
        self.source = sources.get(_get(obs, "run_id"))
        self.key = _get(obs, "claim_key")
        self.name = norm(_get(fact, "entity_name"))
        self.ntok = _tokens(self.name)
        self.target = norm(_get(fact, "target_name"))
        self.ttok = _tokens(self.target)
        self.slot = norm(_get(fact, "attribute") or _get(fact, "relation"))
        value = _get(fact, "value")
        self.value = None if value is None else norm(str(value))
        evidence = _get(fact, "evidence")
        location = _get(evidence, "location")
        start = _get(location, "start")
        end = _get(location, "end")
        if _number(start) and _number(end):
            self.span = (_get(evidence, "source_id"), start, end)
        else:
            self.span = None


def _score(a, b):
    if a.kind != b.kind or a.etype != b.etype or a.source != b.source:
        return 0
    if a.key == b.key:
        return 99
    slot = a.slot == b.slot
    value = a.value is not None and a.value == b.value
    if not _similar(a.name, a.ntok, b.name, b.ntok):
        return 0
    if a.kind == "relationship" and not _similar(a.target, a.ttok, b.target, b.ttok):
        return 0
    if a.kind == "attribute" and not (slot or value):
        return 0
    overlap = (
        a.span is not None
        and b.span is not None
        and a.span[0] == b.span[0]
        and a.span[1] < b.span[2]
        and b.span[1] < a.span[2]
    )
    return 1 + overlap + (a.kind == "entity" or slot) + value


def tokens(text):
    return _tokens(_load(".").normalize(text))


def similar(a, b):
    norm = _load(".").normalize
    na = norm(a)
    nb = norm(b)
    return _similar(na, _tokens(na), nb, _tokens(nb))


def score(x, y, sources):
    norm = _load(".").normalize
    return _score(_Obs(x, sources, norm), _Obs(y, sources, norm))


def claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def _parse(raw):
    if not raw.endswith(b"\n"):
        return None
    try:
        record = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    if isinstance(record, dict) and all(field in record for field in _FIELDS):
        return record
    return None


def _read(path):
    if not os.path.exists(path):
        return [], 0
    with open(path, "rb") as f:
        data = f.read()
    parts = data.split(b"\n")
    lines = [part + b"\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    entries = []
    offset = 0
    for n, raw in enumerate(lines, 1):
        offset += len(raw)
        entries.append((n, raw, _parse(raw), offset))
    if entries and entries[-1][2] is None:
        entries.pop()
    seen = set()
    for n, _raw, record, _end in entries:
        if record is None:
            raise RegistryError(
                f"cannot read {path} line {n}: not a claim record; restore it from a "
                "backup or remove the file to number the claims afresh"
            )
        oid = record["observation_id"]
        if oid in seen:
            raise RegistryError(f"cannot read {path} line {n}: observation {oid} is registered twice")
        seen.add(oid)
    return entries, len(data)


def _index_keys(feat):
    bucket = (feat.kind, feat.etype, feat.source)
    keys = [("k", bucket, feat.key), ("n", bucket, feat.name)]
    keys.extend(("t", bucket, tok) for tok in feat.ntok)
    return keys


def assign(ledger, ledger_dir, *, repo_root="."):
    norm = _load(repo_root).normalize
    observations = list(_get(ledger, "observations"))
    sources = {_get(run, "run_id"): _get(run, "source_id") for run in _get(ledger, "runs")}
    oids = [_get(obs, "observation_id") for obs in observations]
    runs_of = [_get(obs, "run_id") for obs in observations]
    run_by_oid = dict(zip(oids, runs_of))

    path = os.path.join(ledger_dir, FILE)
    entries, size = _read(path)
    if entries:
        run = run_by_oid.get(entries[-1][2]["observation_id"])
        recorded = {entry[2]["observation_id"] for entry in entries}
        if any(r == run and oid not in recorded for oid, r in zip(oids, runs_of)):
            while entries and run_by_oid.get(entries[-1][2]["observation_id"]) == run:
                entries.pop()
    end = entries[-1][3] if entries else 0
    if end < size:
        os.truncate(path, end)
    registered = {entry[2]["observation_id"]: entry[2] for entry in entries}

    feats = [_Obs(obs, sources, norm) for obs in observations]
    owner = {}
    first = {}
    id_runs = {}
    index = {}

    def add(pos, cid):
        owner[pos] = cid
        first[cid] = min(first.get(cid, pos), pos)
        id_runs.setdefault(cid, set()).add(runs_of[pos])
        for key in _index_keys(feats[pos]):
            index.setdefault(key, []).append(pos)

    pending = []
    for pos, oid in enumerate(oids):
        if oid in registered:
            add(pos, registered[oid]["claim_id"])
        else:
            pending.append(pos)

    by_run = {}
    for pos in pending:
        by_run.setdefault(runs_of[pos], {}).setdefault(feats[pos].key, []).append(pos)

    new_records = []
    for run, grouped in by_run.items():
        groups = list(grouped.values())
        candidates = []
        for gi, group in enumerate(groups):
            near = set()
            for p in group:
                for key in _index_keys(feats[p]):
                    near.update(index.get(key, ()))
            best = {}
            for m in sorted(near):
                cid = owner[m]
                if run in id_runs[cid]:
                    continue
                s = max(_score(feats[p], feats[m]) for p in group)
                if s > best.get(cid, (0, None))[0]:
                    best[cid] = (s, m)
            for cid, (s, m) in best.items():
                if s >= MIN_SCORE:
                    candidates.append((-s, gi, first[cid], cid, m))
        candidates.sort()
        joined = {}
        taken = set()
        for neg, gi, _first, cid, m in candidates:
            if gi not in joined and cid not in taken:
                joined[gi] = (cid, -neg, m)
                taken.add(cid)
        run_records = []
        for gi, group in enumerate(groups):
            if gi in joined:
                cid, s, m = joined[gi]
                rule = "key" if s == 99 else "match"
                matched = oids[m]
            else:
                cid, rule, matched = claim_id(oids[group[0]]), "new", None
            for pos in group:
                run_records.append((pos, cid, {
                    "observation_id": oids[pos],
                    "claim_id": cid,
                    "claim_key": feats[pos].key,
                    "rule": rule,
                    "matched": matched,
                }))
        run_records.sort(key=lambda item: item[0])
        for pos, cid, record in run_records:
            add(pos, cid)
            new_records.append(record)

    if new_records:
        data = "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in new_records
        ).encode("utf-8")
        with open(path, "ab") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())

    ids = {}
    keys = {}
    for pos, oid in enumerate(oids):
        ids[oid] = owner[pos]
        keys.setdefault(owner[pos], feats[pos].key)
    joins = [
        entry[2] for entry in entries
        if entry[2]["rule"] == "match" and entry[2]["observation_id"] in run_by_oid
    ]
    joins.extend(record for record in new_records if record["rule"] == "match")
    return ClaimIds(ids=ids, keys=keys, joins=joins)


def remove(ledger_dir, observation_ids):
    path = os.path.join(ledger_dir, FILE)
    entries, _size = _read(path)
    kept = [entry[1] for entry in entries if entry[2]["observation_id"] not in observation_ids]
    removed = len(entries) - len(kept)
    if removed:
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b"".join(kept))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    return removed
