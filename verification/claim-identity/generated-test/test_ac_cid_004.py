# hotdocs-criterion: sha256:debad5aeba7d009555e4b57279e6ef32df12bd3057b9cbee6e15612cfc5ca2f3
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


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _evidence(start, end, quote):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": quote,
        "confidence": 0.9,
    }


def _fact(kind, entity_type, entity_name, start, end, attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(start, end, entity_name),
    }


def _run(fl, digest, n):
    rid = fl.run_id("s", "hash-s", "model-x", "p1", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "hash-s",
        "model": "model-x",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": "2026-01-0" + str(n) + "T00:00:00Z",
    }


def _obs(fl, run, fact):
    rid = run["run_id"]
    return {
        "observation_id": fl.observation_id(rid, fact),
        "run_id": rid,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(fl, tmp_path):
    r1 = _run(fl, "d1", 1)
    r2 = _run(fl, "d2", 2)
    r3 = _run(fl, "d3", 3)
    o1 = _obs(fl, r1, _fact("entity", "decision", "jog dial for volume", 0, 30))
    o2 = _obs(fl, r1, _fact("attribute", "decision", "jog dial for volume", 0, 30,
                            attribute="status", value="accepted", value_type="string"))
    o3 = _obs(fl, r2, _fact("entity", "decision", "jog dial for volume", 0, 30))
    o4 = _obs(fl, r2, _fact("entity", "component", "knob", 40, 50))
    o5 = _obs(fl, r3, _fact("entity", "component", "knob", 40, 50))
    o6 = _obs(fl, r3, _fact("relationship", "decision", "jog dial for volume", 0, 50,
                            target_type="component", target_name="knob", relation="uses"))
    r4 = _run(fl, "d4", 4)
    o7 = _obs(fl, r4, _fact("entity", "decision", "jog-dial for volume level", 0, 30))
    src = tmp_path / "ledger"
    fl.append(str(src), [r1, r2, r3], [o1, o2, o3, o4, o5, o6], [])
    ledger = fl.read(str(src))
    fl.append(str(src), [r4], [o7], [])
    ledger2 = fl.read(str(src))
    obs = [o1, o2, o3, o4, o5, o6]
    return ledger, ledger2, [o["observation_id"] for o in obs], o7["observation_id"]


def test_ac_cid_004(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger, ledger2, oids, o7id = _build(fl, tmp_path)
    assert len(set(oids)) == 6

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
    assert set(field(res1, "ids").keys()) == set(oids)

    mtime = os.stat(f1).st_mtime_ns
    time.sleep(0.05)
    res3 = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    assert res3 == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime

    res4 = claim_identity.assign(ledger2, str(d1), repo_root=repo_root)
    after = f1.read_bytes()
    old_lines = bytes1.splitlines(keepends=True)
    new_lines = after.splitlines(keepends=True)
    assert len(old_lines) == 6
    assert new_lines[:6] == old_lines
    ids_before = field(res1, "ids")
    ids_after = field(res4, "ids")
    for oid in oids:
        assert ids_after[oid] == ids_before[oid]
    assert ids_after[o7id] == ids_after[oids[0]]