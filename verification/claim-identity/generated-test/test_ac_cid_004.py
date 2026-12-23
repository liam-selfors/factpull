# hotdocs-criterion: sha256:f6d04feae58e1b9d05ee679f105ef407883ee3066184c1ce26705d5b41d54fbe
"""AC-CID-004: assign is deterministic, idempotent, and keeps earlier IDs.

Covers R-CID-002.
"""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    candidates = []
    try:
        here = Path(claim_identity.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        try:
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            return load_module(str(path), "fact_ledger").Ledger
        except Exception:
            continue
    return _FallbackLedger


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version,
                            str(pass_no), output_digest]))


def _observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False))


SOURCE = "s"


def _fact(kind, entity_type, name, start, end, attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": SOURCE,
            "location": {"start": start, "end": end},
            "quote": name,
            "confidence": 0.9,
        },
    }


def _run(n):
    digest = "out" + str(n)
    rid = _run_id(SOURCE, "hash-s", "model-x", "v1", n, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": SOURCE,
        "content_hash": "hash-s",
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": n,
        "output_digest": digest,
        "started_at": "2026-01-0" + str(n) + "T00:00:00Z",
    }


def _obs(run, fact):
    rid = run["run_id"]
    return {
        "observation_id": _observation_id(rid, fact),
        "run_id": rid,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build():
    Ledger = _ledger_class()
    r1, r2, r3, r4 = _run(1), _run(2), _run(3), _run(4)
    o1 = _obs(r1, _fact("entity", "decision", "jog dial for volume", 0, 25))
    o2 = _obs(r1, _fact("entity", "decision", "battery sleep mode", 100, 130))
    o3 = _obs(r2, _fact("entity", "decision", "Jog  Dial for Volume", 0, 25))
    o4 = _obs(r2, _fact("attribute", "decision", "battery sleep mode", 100, 130,
                        attribute="status", value="accepted", value_type="string"))
    o5 = _obs(r3, _fact("entity", "component", "volume knob", 200, 220))
    o6 = _obs(r3, _fact("entity", "decision", "LED colour scheme", 300, 330))
    o7 = _obs(r4, _fact("entity", "decision", "jog-dial for volume level", 0, 30))
    base = Ledger(runs=[r1, r2, r3], observations=[o1, o2, o3, o4, o5, o6], events=[])
    extended = Ledger(runs=[r1, r2, r3, r4],
                      observations=[o1, o2, o3, o4, o5, o6, o7], events=[])
    return base, extended, [o1, o2, o3, o4, o5, o6, o7]


def test_ac_cid_004(tmp_path):
    repo_root = tmp_path / "root"
    repo_root.mkdir()
    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()

    ledger, extended, obs = _build()
    oids = [o["observation_id"] for o in obs]
    assert len(set(oids)) == 7

    res1 = claim_identity.assign(ledger, str(d1), repo_root=str(repo_root))
    res2 = claim_identity.assign(ledger, str(d2), repo_root=str(repo_root))

    f1 = d1 / claim_identity.FILE
    f2 = d2 / claim_identity.FILE
    assert res1 == res2
    bytes1 = f1.read_bytes()
    assert bytes1 == f2.read_bytes()
    lines1 = bytes1.decode("utf-8").splitlines(keepends=True)
    assert len(lines1) == 6

    ids1 = dict(field(res1, "ids"))
    assert set(ids1) == set(oids[:6])

    # Second call on d1: same result, file untouched.
    mtime_before = os.stat(f1).st_mtime_ns
    time.sleep(0.05)
    res3 = claim_identity.assign(ledger, str(d1), repo_root=str(repo_root))
    assert res3 == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime_before

    # Add run r4 with o7, which should join o1's ID.
    res4 = claim_identity.assign(extended, str(d1), repo_root=str(repo_root))
    lines4 = f1.read_bytes().decode("utf-8").splitlines(keepends=True)
    assert lines4[:6] == lines1
    assert len(lines4) == 7

    ids4 = field(res4, "ids")
    for oid in oids[:6]:
        assert ids4[oid] == ids1[oid]
    assert ids4[oids[6]] == ids4[oids[0]]