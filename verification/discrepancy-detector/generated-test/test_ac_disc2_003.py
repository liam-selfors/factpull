# hotdocs-criterion: sha256:f431cb4dad6b1e1f7a9044526f6e40fd8215e3af1e61609e6d42a45a34dcace3
import hashlib
import importlib.util
import sys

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
    "import hashlib\n"
    "import json\n"
    "import os\n"
    "from dataclasses import dataclass, field\n"
    "\n"
    "FILES = ('runs.jsonl', 'observations.jsonl', 'audit.jsonl')\n"
    "\n"
    "\n"
    "class LedgerError(Exception):\n"
    "    pass\n"
    "\n"
    "\n"
    "@dataclass(eq=True)\n"
    "class Ledger:\n"
    "    runs: list = field(default_factory=list)\n"
    "    observations: list = field(default_factory=list)\n"
    "    events: list = field(default_factory=list)\n"
    "\n"
    "\n"
    "def normalize(text):\n"
    "    if text is None:\n"
    "        return ''\n"
    "    return ' '.join(str(text).casefold().split())\n"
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
    "                 normalize(fact['relation']), fact['target_type'], normalize(fact['target_name'])]\n"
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
    "    lists = [_read_file(os.path.join(ledger_dir, f)) for f in FILES]\n"
    "    return Ledger(runs=lists[0], observations=lists[1], events=lists[2])\n"
    "\n"
    "\n"
    "def append(ledger_dir, runs, observations, events):\n"
    "    os.makedirs(ledger_dir, exist_ok=True)\n"
    "    cur = read(ledger_dir)\n"
    "    have_runs = set(r['run_id'] for r in cur.runs)\n"
    "    have_obs = set(o['observation_id'] for o in cur.observations)\n"
    "    batches = [\n"
    "        [r for r in runs if r['run_id'] not in have_runs],\n"
    "        [o for o in observations if o['observation_id'] not in have_obs],\n"
    "        list(events),\n"
    "    ]\n"
    "    for name, batch in zip(FILES, batches):\n"
    "        with open(os.path.join(ledger_dir, name), 'a', encoding='utf-8') as fh:\n"
    "            for rec in batch:\n"
    "                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + '\\n')\n"
)


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
    return {
        "kind": "attribute", "entity_type": "decision", "entity_name": name,
        "attribute": "value", "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(),
    }


def _entity(etype, name, confidence=0.9):
    return {
        "kind": "entity", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(confidence),
    }


def _rel():
    return {
        "kind": "relationship", "entity_type": "decision", "entity_name": "Remove LCD",
        "attribute": None, "value": None, "value_type": None,
        "target_type": "decision", "target_name": "Basic LCD", "relation": "supersedes",
        "evidence": _evidence(),
    }


def _event_dict(e):
    return {k: field(e, k) for k in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")}


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    repo_root = tmp_path / "repo"
    fl_dir = repo_root / "gen" / "fact-ledger"
    fl_dir.mkdir(parents=True)
    fl_path = fl_dir / "fact_ledger.py"
    fl_path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")

    saved = sys.modules.get("fact_ledger")
    try:
        fl = load_module(str(fl_path), "fact_ledger")
        _run_scenario(fl, str(repo_root))
    finally:
        if saved is not None:
            sys.modules["fact_ledger"] = saved
        else:
            sys.modules.pop("fact_ledger", None)


def _run_scenario(fl, repo_root):
    def mkrun(content_hash, pass_no, started_at):
        digest = "d" + content_hash + str(pass_no)
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid, "kind": "extract", "source_id": "s", "content_hash": content_hash,
            "model": "m", "prompt_version": "p", "pass_no": pass_no,
            "output_digest": digest, "started_at": started_at,
        }

    r0 = mkrun("h0", 1, "2026-12-01T10:00:00Z")
    r1 = mkrun("h1", 1, "2026-12-09T10:00:00Z")
    r2 = mkrun("h1", 2, "2026-12-09T10:00:01Z")
    runs = [r0, r1, r2]

    def mkobs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    o0 = mkobs(r0, _attr("Case thickness", "3 cm"))
    o1 = mkobs(r1, _attr("Case thickness", "2.5 cm"))
    o2 = mkobs(r2, _attr("case thickness", "2.5 cm"))
    o3 = mkobs(r1, _entity("action_item", "Write report"))
    o4 = mkobs(r1, _attr("Case thickness", "2 cm"))
    o5 = mkobs(r1, _rel())
    o6 = mkobs(r2, _rel())
    o7 = mkobs(r1, _entity("risk", "Yellow", 0.6))
    o8 = mkobs(r2, _entity("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}

    vc_key = fl.claim_key(_attr("Case thickness", "x"))
    un_key = fl.claim_key(_entity("action_item", "Write report"))
    sup_key = fl.claim_key(_rel())
    vc_id = _h16("value_conflict|" + vc_key)
    un_id = _h16("unstable|" + un_key)
    sup_id = _h16("superseded|" + sup_key)

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    d1 = discrepancy_detector.detect(ledger, current, now=now1, repo_root=repo_root)
    ev1 = list(field(d1, "new_events"))
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in ev1] == [
        (vc_id, "opened"), (un_id, "opened"), (sup_id, "accepted"),
    ]
    for e in ev1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == _h16(field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1)
    assert field(ev1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": _h16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z", "discrepancy_id": vc_id, "action": "resolved",
        "actor": "person:reviewer", "note": None, "value": "2.5 cm", "fingerprint": "2 cm|2.5 cm",
    }
    events2 = [_event_dict(e) for e in ev1] + [resolved]
    obs2 = [o for o in observations if o is not o3]
    ledger2 = fl.Ledger(runs=list(runs), observations=list(obs2), events=list(events2))
    d2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)
    vc2 = [d for d in field(d2, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc2) == 1
    assert field(vc2[0], "status") == "resolved"
    claims2 = [c for c in field(d2, "claims") if field(c, "claim_key") == vc_key]
    assert len(claims2) == 1
    assert field(claims2[0], "current_value") == "2.5 cm"
    ev2 = list(field(d2, "new_events"))
    assert len(ev2) == 1
    assert field(ev2[0], "action") == "closed"
    assert field(ev2[0], "discrepancy_id") == un_id
    assert field(ev2[0], "note") == "no longer observed"
    assert field(ev2[0], "fingerprint") is None
    assert field(ev2[0], "at") == now2
    assert field(ev2[0], "event_id") == _h16(un_id + "|closed|" + now2)

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = mkobs(r2, _attr("Case thickness", "4 cm"))
    obs3 = obs2 + [o9]
    events3 = events2 + [_event_dict(e) for e in ev2]
    ledger3 = fl.Ledger(runs=list(runs), observations=list(obs3), events=list(events3))
    d3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)
    vc3 = [d for d in field(d3, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc3) == 1
    assert field(vc3[0], "status") == "open"
    assert list(field(vc3[0], "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3[0], "opened_at") == now3
    ev3 = list(field(d3, "new_events"))
    reopened = [e for e in ev3 if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"]
    assert len(reopened) == 1
    assert field(reopened[0], "at") == now3
    assert field(reopened[0], "event_id") == _h16(vc_id + "|reopened|" + now3)