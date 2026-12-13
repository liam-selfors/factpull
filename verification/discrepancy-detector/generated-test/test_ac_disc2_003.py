# hotdocs-criterion: sha256:a2e6ffab8f042a25a6b73f390818727aa1856f45eebbf92105ff620a25cdf7f6
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_FACT_LEDGER = (
    "import dataclasses\n"
    "import hashlib\n"
    "import json\n"
    "import os\n"
    "import re\n"
    "\n"
    "FILES = ('runs.jsonl', 'observations.jsonl', 'audit.jsonl')\n"
    "\n"
    "\n"
    "class LedgerError(Exception):\n"
    "    pass\n"
    "\n"
    "\n"
    "@dataclasses.dataclass(eq=True)\n"
    "class Ledger:\n"
    "    runs: list\n"
    "    observations: list\n"
    "    events: list\n"
    "\n"
    "\n"
    "def normalize(text):\n"
    "    if text is None:\n"
    "        return ''\n"
    "    return re.sub(r'\\s+', ' ', str(text).casefold()).strip()\n"
    "\n"
    "\n"
    "def claim_key(fact):\n"
    "    kind = fact['kind']\n"
    "    if kind == 'entity':\n"
    "        parts = ['entity', fact['entity_type'], normalize(fact['entity_name'])]\n"
    "    elif kind == 'attribute':\n"
    "        parts = ['attribute', fact['entity_type'], normalize(fact['entity_name']),\n"
    "                 normalize(fact['attribute'])]\n"
    "    else:\n"
    "        parts = ['relationship', fact['entity_type'], normalize(fact['entity_name']),\n"
    "                 normalize(fact['relation']), fact['target_type'],\n"
    "                 normalize(fact['target_name'])]\n"
    "    return '|'.join(parts)\n"
    "\n"
    "\n"
    "def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):\n"
    "    text = '|'.join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])\n"
    "    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def observation_id(run_id, fact):\n"
    "    text = run_id + '|' + json.dumps(fact, sort_keys=True, separators=(',', ':'), ensure_ascii=False)\n"
    "    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def _read_file(path):\n"
    "    out = []\n"
    "    if not os.path.exists(path):\n"
    "        return out\n"
    "    with open(path, encoding='utf-8') as fh:\n"
    "        for n, line in enumerate(fh, 1):\n"
    "            if not line.strip():\n"
    "                continue\n"
    "            try:\n"
    "                rec = json.loads(line)\n"
    "            except ValueError:\n"
    "                raise LedgerError(os.path.basename(path) + ':' + str(n))\n"
    "            if not isinstance(rec, dict):\n"
    "                raise LedgerError(os.path.basename(path) + ':' + str(n))\n"
    "            out.append(rec)\n"
    "    return out\n"
    "\n"
    "\n"
    "def read(ledger_dir):\n"
    "    return Ledger(\n"
    "        runs=_read_file(os.path.join(ledger_dir, FILES[0])),\n"
    "        observations=_read_file(os.path.join(ledger_dir, FILES[1])),\n"
    "        events=_read_file(os.path.join(ledger_dir, FILES[2])),\n"
    "    )\n"
    "\n"
    "\n"
    "def append(ledger_dir, runs, observations, events):\n"
    "    os.makedirs(ledger_dir, exist_ok=True)\n"
    "    for name in FILES:\n"
    "        p = os.path.join(ledger_dir, name)\n"
    "        if not os.path.exists(p):\n"
    "            open(p, 'w', encoding='utf-8').close()\n"
    "    existing = read(ledger_dir)\n"
    "    run_ids = set(r['run_id'] for r in existing.runs)\n"
    "    obs_ids = set(o['observation_id'] for o in existing.observations)\n"
    "    with open(os.path.join(ledger_dir, FILES[0]), 'a', encoding='utf-8') as fh:\n"
    "        for r in runs:\n"
    "            if r['run_id'] not in run_ids:\n"
    "                run_ids.add(r['run_id'])\n"
    "                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\\n')\n"
    "    with open(os.path.join(ledger_dir, FILES[1]), 'a', encoding='utf-8') as fh:\n"
    "        for o in observations:\n"
    "            if o['observation_id'] not in obs_ids:\n"
    "                obs_ids.add(o['observation_id'])\n"
    "                fh.write(json.dumps(o, ensure_ascii=False, sort_keys=True) + '\\n')\n"
    "    with open(os.path.join(ledger_dir, FILES[2]), 'a', encoding='utf-8') as fh:\n"
    "        for e in events:\n"
    "            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + '\\n')\n"
)


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evidence(confidence):
    return {"source_id": "s", "location": {"start": 0, "end": 1}, "quote": "q", "confidence": confidence}


def attr_fact(name, value, confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(confidence),
    }


def entity_fact(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(confidence),
    }


def rel_fact(name, relation, target_type, target_name, confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(confidence),
    }


def event_to_dict(ev):
    return {
        name: field(ev, name)
        for name in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def find(items, name, value):
    return [i for i in items if field(i, name) == value]


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    repo_root = tmp_path / "repo"
    fl_dir = repo_root / "gen" / "fact-ledger"
    fl_dir.mkdir(parents=True)
    fl_path = fl_dir / "fact_ledger.py"
    fl_path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")

    had_prev = "fact_ledger" in sys.modules
    prev = sys.modules.get("fact_ledger")
    try:
        fact_ledger = load_module(str(fl_path), "fact_ledger")
        _run_scenario(fact_ledger, str(repo_root))
    finally:
        if had_prev:
            sys.modules["fact_ledger"] = prev
        else:
            sys.modules.pop("fact_ledger", None)


def _run_scenario(fact_ledger, repo_root):
    def make_run(content_hash, pass_no, started_at, digest):
        rid = fact_ledger.run_id("s", content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started_at,
        }

    def make_obs(run, fact):
        return {
            "observation_id": fact_ledger.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fact_ledger.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r0, r1, r2]

    o0 = make_obs(r0, attr_fact("Case thickness", "3 cm"))
    o1 = make_obs(r1, attr_fact("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, attr_fact("case thickness", "2.5 cm"))
    o3 = make_obs(r1, entity_fact("action_item", "Write report"))
    o4 = make_obs(r1, attr_fact("Case thickness", "2 cm"))
    o5 = make_obs(r1, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = make_obs(r2, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    o8 = make_obs(r2, entity_fact("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}
    ct_key = o1["claim_key"]
    wr_key = o3["claim_key"]
    rl_key = o5["claim_key"]
    vc_id = sha16("value_conflict|" + ct_key)
    un_id = sha16("unstable|" + wr_key)
    su_id = sha16("superseded|" + rl_key)
    assert discrepancy_detector.discrepancy_id("value_conflict", ct_key) == vc_id

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = fact_ledger.Ledger(runs=list(runs), observations=list(observations), events=[])
    det = discrepancy_detector.detect(ledger, current, now=now1, repo_root=repo_root)
    ev1 = list(field(det, "new_events"))
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in ev1] == [
        (vc_id, "opened"),
        (un_id, "opened"),
        (su_id, "accepted"),
    ]
    for e in ev1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == sha16(
            field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1
        )
    assert field(ev1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events2 = [event_to_dict(e) for e in ev1] + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = fact_ledger.Ledger(runs=list(runs), observations=list(observations2), events=list(events2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    vc2 = find(field(det2, "discrepancies"), "discrepancy_id", vc_id)
    assert len(vc2) == 1
    assert field(vc2[0], "status") == "resolved"
    ct_claims = find(field(det2, "claims"), "claim_key", ct_key)
    assert len(ct_claims) == 1
    assert field(ct_claims[0], "current_value") == "2.5 cm"

    ev2 = list(field(det2, "new_events"))
    assert len(ev2) == 1
    closed = ev2[0]
    assert field(closed, "action") == "closed"
    assert field(closed, "discrepancy_id") == un_id
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None
    assert field(closed, "at") == now2
    assert field(closed, "event_id") == sha16(un_id + "|closed|" + now2)

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3 = events2 + [event_to_dict(e) for e in ev2]
    ledger3 = fact_ledger.Ledger(runs=list(runs), observations=list(observations3), events=list(events3))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = find(field(det3, "discrepancies"), "discrepancy_id", vc_id)
    assert len(vc3) == 1
    assert field(vc3[0], "status") == "open"
    assert list(field(vc3[0], "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3[0], "opened_at") == now3

    ev3 = list(field(det3, "new_events"))
    reopened = [
        e for e in ev3
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
    ]
    assert len(reopened) == 1
    assert field(reopened[0], "at") == now3
    assert field(reopened[0], "actor") == "rule:detector"
    assert field(reopened[0], "fingerprint") == "2 cm|2.5 cm|4 cm"
    assert field(reopened[0], "event_id") == sha16(vc_id + "|reopened|" + now3)