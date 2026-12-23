# hotdocs-criterion: sha256:d3615ed1d3b1c2fae94f63c205d75f88f6288a42bb9840b2b37b2c162f83a7ff
import importlib.util
import os
import sys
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
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(name, start, end):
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
            "quote": name,
            "confidence": 0.9,
        },
    }


def _run(fl, pass_no):
    digest = "digest-" + str(pass_no)
    rid = fl.run_id("s", "hash-s", "model-m", "v1", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "hash-s",
        "model": "model-m",
        "prompt_version": "v1",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": "2026-01-0" + str(pass_no) + "T00:00:00Z",
    }


def _obs(fl, run, fact, n):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": "msg-" + str(n),
    }


def _build(fl):
    r1 = _run(fl, 1)
    r2 = _run(fl, 2)
    r3 = _run(fl, 3)
    o1 = _obs(fl, r1, _fact("jog-dial for volume", 0, 30), 1)
    o2 = _obs(fl, r1, _fact("touchscreen for navigation", 40, 80), 2)
    o3 = _obs(fl, r2, _fact("Jog-Dial  for Volume", 0, 30), 3)
    o4 = _obs(fl, r2, _fact("touchscreen navigation", 40, 80), 4)
    o5 = _obs(fl, r3, _fact("haptic feedback", 90, 120), 5)
    o6 = _obs(fl, r3, _fact("voice control", 130, 160), 6)
    runs = [r1, r2, r3]
    observations = [o1, o2, o3, o4, o5, o6]
    ledger = fl.Ledger(runs=runs, observations=observations, events=[])

    r4 = _run(fl, 4)
    o7 = _obs(fl, r4, _fact("jog-dial for volume level", 0, 30), 7)
    extended = fl.Ledger(
        runs=runs + [r4], observations=observations + [o7], events=[]
    )
    obs_ids = [o["observation_id"] for o in observations + [o7]]
    return ledger, extended, obs_ids


def test_ac_cid_004_assign_is_deterministic_stable_and_extends(tmp_path):
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger, extended, obs_ids = _build(fl)
    assert len(set(obs_ids)) == 7

    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    f1 = d1 / claim_identity.FILE
    f2 = d2 / claim_identity.FILE

    # Same ledger, two empty dirs: equal results, same bytes.
    res1 = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    res2 = claim_identity.assign(ledger, str(d2), repo_root=repo_root)
    assert res1 == res2
    bytes1 = f1.read_bytes()
    assert bytes1 == f2.read_bytes()
    lines1 = bytes1.decode("utf-8").splitlines(keepends=True)
    assert len(lines1) == 6

    ids1 = field(res1, "ids")
    for oid in obs_ids[:6]:
        assert oid in ids1

    # Again on d1: same result, file untouched.
    mtime_before = os.stat(f1).st_mtime_ns
    res1b = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    assert res1b == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime_before

    # Extended ledger with r4/o7.
    res3 = claim_identity.assign(extended, str(d1), repo_root=repo_root)
    lines3 = f1.read_bytes().decode("utf-8").splitlines(keepends=True)
    assert len(lines3) == 7
    assert lines3[:6] == lines1
    ids3 = field(res3, "ids")
    for oid in obs_ids[:6]:
        assert ids3[oid] == ids1[oid]
    assert ids3[obs_ids[6]] == ids3[obs_ids[0]]