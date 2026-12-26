# hotdocs-criterion: sha256:6957229dc72a92f83cb6778bcf9deb858fb1e26cfa390ea1860127a2a4a4ba2e
"""AC-CID-004: assign is deterministic, idempotent and keeps registered IDs.

Covers R-CID-002.
"""
import importlib.util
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


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _entity(name, start, end, quote):
    return {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _run(fl, digest):
    rid = fl.run_id("s", "h" * 64, "model-x", "v1", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h" * 64,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": "2026-01-01T00:00:0" + digest[-1] + "Z",
    }


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(fl, store):
    r1 = _run(fl, "d1")
    r2 = _run(fl, "d2")
    r3 = _run(fl, "d3")
    o1 = _obs(fl, r1, _entity("jog dial for volume", 0, 25, "jog dial for volume"))
    o2 = _obs(fl, r1, _entity("battery pack", 40, 60, "battery pack"))
    o3 = _obs(fl, r2, _entity("Jog dial  for volume", 0, 25, "Jog dial for volume"))
    o4 = _obs(fl, r2, _entity("metal case", 70, 80, "metal case"))
    o5 = _obs(fl, r3, _entity("battery pack", 41, 61, "battery pack"))
    o6 = _obs(fl, r3, _entity("usb port", 90, 98, "usb port"))
    obs = [o1, o2, o3, o4, o5, o6]
    fl.append(str(store), [r1, r2, r3], obs, [])
    return obs


def test_ac_cid_004(tmp_path):
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    store = tmp_path / "ledger_store"
    obs = _build(fl, store)
    ledger = fl.read(str(store))
    assert len(ledger.observations) == 6

    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()

    res1 = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    res2 = claim_identity.assign(ledger, str(d2), repo_root=repo_root)
    assert res1 == res2
    f1 = d1 / claim_identity.FILE
    f2 = d2 / claim_identity.FILE
    bytes1 = f1.read_bytes()
    assert bytes1 == f2.read_bytes()

    ids1 = field(res1, "ids")
    oid = [o["observation_id"] for o in obs]
    for o in oid:
        assert o in ids1

    # Second call on d1: same result, file untouched.
    mtime_before = os.stat(f1).st_mtime_ns
    time.sleep(1.1)
    res_again = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    assert res_again == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime_before

    # Add run r4 of "s" holding o7.
    r4 = _run(fl, "d4")
    o7 = _obs(fl, r4, _entity("jog-dial for volume level", 0, 30, "jog-dial for volume level"))
    fl.append(str(store), [r4], [o7], [])
    ledger2 = fl.read(str(store))
    assert len(ledger2.observations) == 7

    res3 = claim_identity.assign(ledger2, str(d1), repo_root=repo_root)
    new_bytes = f1.read_bytes()
    old_lines = bytes1.split(b"\n")[:6]
    new_lines = new_bytes.split(b"\n")[:6]
    assert len(old_lines) == 6
    assert new_lines == old_lines

    ids3 = field(res3, "ids")
    for o in oid:
        assert ids3[o] == ids1[o]
    assert ids3[o7["observation_id"]] == ids3[oid[0]]