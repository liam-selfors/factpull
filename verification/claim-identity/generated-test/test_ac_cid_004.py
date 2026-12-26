# hotdocs-criterion: sha256:cb9dbcf8f88480b6a92358014df69a8f1b8b30c718bfbf9fd61809bc8d84545b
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


FAKE_FACT_LEDGER = (
    "import hashlib\n"
    "import json\n"
    "import os\n"
    "import re\n"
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
    "    return '|'.join(str(p) for p in parts)\n"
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
    "                raise LedgerError(path + ' line ' + str(n))\n"
    "            if not isinstance(rec, dict):\n"
    "                raise LedgerError(path + ' line ' + str(n))\n"
    "            out.append(rec)\n"
    "    return out\n"
    "\n"
    "\n"
    "def append(ledger_dir, runs, observations, events):\n"
    "    os.makedirs(ledger_dir, exist_ok=True)\n"
    "    paths = [os.path.join(ledger_dir, f) for f in FILES]\n"
    "    for p in paths:\n"
    "        if not os.path.exists(p):\n"
    "            open(p, 'a', encoding='utf-8').close()\n"
    "    have_runs = set(r['run_id'] for r in _read_file(paths[0]))\n"
    "    have_obs = set(o['observation_id'] for o in _read_file(paths[1]))\n"
    "    with open(paths[0], 'a', encoding='utf-8') as fh:\n"
    "        for r in runs:\n"
    "            if r['run_id'] not in have_runs:\n"
    "                have_runs.add(r['run_id'])\n"
    "                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\\n')\n"
    "    with open(paths[1], 'a', encoding='utf-8') as fh:\n"
    "        for o in observations:\n"
    "            if o['observation_id'] not in have_obs:\n"
    "                have_obs.add(o['observation_id'])\n"
    "                fh.write(json.dumps(o, ensure_ascii=False, sort_keys=True) + '\\n')\n"
    "    with open(paths[2], 'a', encoding='utf-8') as fh:\n"
    "        for e in events:\n"
    "            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + '\\n')\n"
    "\n"
    "\n"
    "def read(ledger_dir):\n"
    "    paths = [os.path.join(ledger_dir, f) for f in FILES]\n"
    "    return Ledger(_read_file(paths[0]), _read_file(paths[1]), _read_file(paths[2]))\n"
)


def setup_fact_ledger(tmp_path):
    repo_root = tmp_path / "repo"
    base = repo_root / "gen" / "fact-ledger"
    base.mkdir(parents=True)
    path = base / "fact_ledger.py"
    path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")
    fl = load_module(str(path), "fact_ledger")
    return fl, str(repo_root)


def make_fact(kind, entity_type, entity_name, start, end, attribute=None, value=None, value_type=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quoted_span": entity_name,
            "confidence": 0.9,
        },
    }


def make_run(fl, digest, started_at):
    rid = fl.run_id("s", "hash-s", "model-x", "v1", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "hash-s",
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": started_at,
    }


def make_obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build_base(fl):
    r1 = make_run(fl, "d1", "2026-01-01T00:00:00Z")
    r2 = make_run(fl, "d2", "2026-01-02T00:00:00Z")
    r3 = make_run(fl, "d3", "2026-01-03T00:00:00Z")
    o1 = make_obs(fl, r1, make_fact("entity", "decision", "jog-dial for volume", 0, 30))
    o2 = make_obs(fl, r1, make_fact("entity", "decision", "battery life", 100, 120))
    o3 = make_obs(fl, r2, make_fact("entity", "decision", "jog-dial for volume", 0, 30))
    o4 = make_obs(fl, r2, make_fact("attribute", "decision", "battery life", 100, 130,
                                    attribute="status", value="open", value_type="string"))
    o5 = make_obs(fl, r3, make_fact("entity", "decision", "battery life", 100, 120))
    o6 = make_obs(fl, r3, make_fact("entity", "person", "Ana", 200, 203))
    return [r1, r2, r3], [o1, o2, o3, o4, o5, o6]


def test_ac_cid_004(tmp_path):
    fl, repo_root = setup_fact_ledger(tmp_path)
    runs, obs = build_base(fl)
    oids = [o["observation_id"] for o in obs]
    assert len(set(oids)) == 6

    ledger_src = tmp_path / "ledger"
    fl.append(str(ledger_src), runs, obs, [])
    ledger = fl.read(str(ledger_src))
    assert len(field(ledger, "observations")) == 6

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
    for oid in oids:
        assert oid in ids1

    mtime_before = os.stat(f1).st_mtime_ns
    time.sleep(0.05)
    res3 = claim_identity.assign(ledger, str(d1), repo_root=repo_root)
    assert res3 == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime_before

    r4 = make_run(fl, "d4", "2026-01-04T00:00:00Z")
    o7 = make_obs(fl, r4, make_fact("entity", "decision", "jog-dial for volume level", 0, 30))
    fl.append(str(ledger_src), [r4], [o7], [])
    ledger2 = fl.read(str(ledger_src))
    assert len(field(ledger2, "observations")) == 7

    res4 = claim_identity.assign(ledger2, str(d1), repo_root=repo_root)
    old_lines = bytes1.decode("utf-8").splitlines(keepends=True)
    new_lines = f1.read_bytes().decode("utf-8").splitlines(keepends=True)
    assert len(old_lines) == 6
    assert new_lines[:6] == old_lines
    ids4 = field(res4, "ids")
    for oid in oids:
        assert ids4[oid] == ids1[oid]
    assert ids4[o7["observation_id"]] == ids4[oids[0]]