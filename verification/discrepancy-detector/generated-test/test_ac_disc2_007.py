# hotdocs-criterion: sha256:fbeceb7c20cffb5a879e8e56468b49b3a1ab0aefa4e3ac13ffafe7dedf14ed3a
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


FACT_LEDGER_SOURCE = (
    "import dataclasses\n"
    "import hashlib\n"
    "import json\n"
    "import os\n"
    "\n"
    "FILES = (\"runs.jsonl\", \"observations.jsonl\", \"audit.jsonl\")\n"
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
    "        return \"\"\n"
    "    return \" \".join(str(text).casefold().split())\n"
    "\n"
    "\n"
    "def claim_key(fact):\n"
    "    kind = fact[\"kind\"]\n"
    "    if kind == \"entity\":\n"
    "        parts = [\"entity\", fact[\"entity_type\"], normalize(fact[\"entity_name\"])]\n"
    "    elif kind == \"attribute\":\n"
    "        parts = [\"attribute\", fact[\"entity_type\"], normalize(fact[\"entity_name\"]),\n"
    "                 normalize(fact[\"attribute\"])]\n"
    "    else:\n"
    "        parts = [\"relationship\", fact[\"entity_type\"], normalize(fact[\"entity_name\"]),\n"
    "                 normalize(fact[\"relation\"]), fact[\"target_type\"],\n"
    "                 normalize(fact[\"target_name\"])]\n"
    "    return \"|\".join(parts)\n"
    "\n"
    "\n"
    "def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):\n"
    "    text = \"|\".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])\n"
    "    return hashlib.sha256(text.encode(\"utf-8\")).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def observation_id(run_id, fact):\n"
    "    text = run_id + \"|\" + json.dumps(fact, sort_keys=True, separators=(\",\", \":\"), ensure_ascii=False)\n"
    "    return hashlib.sha256(text.encode(\"utf-8\")).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def _read_file(path):\n"
    "    records = []\n"
    "    if not os.path.exists(path):\n"
    "        return records\n"
    "    with open(path, encoding=\"utf-8\") as handle:\n"
    "        for number, line in enumerate(handle, 1):\n"
    "            if not line.strip():\n"
    "                continue\n"
    "            try:\n"
    "                record = json.loads(line)\n"
    "            except ValueError:\n"
    "                record = None\n"
    "            if not isinstance(record, dict):\n"
    "                raise LedgerError(os.path.basename(path) + \":\" + str(number))\n"
    "            records.append(record)\n"
    "    return records\n"
    "\n"
    "\n"
    "def append(ledger_dir, runs, observations, events):\n"
    "    os.makedirs(ledger_dir, exist_ok=True)\n"
    "    paths = [os.path.join(ledger_dir, name) for name in FILES]\n"
    "    for path in paths:\n"
    "        if not os.path.exists(path):\n"
    "            open(path, \"w\", encoding=\"utf-8\").close()\n"
    "    known_runs = set(r[\"run_id\"] for r in _read_file(paths[0]))\n"
    "    known_obs = set(o[\"observation_id\"] for o in _read_file(paths[1]))\n"
    "    with open(paths[0], \"a\", encoding=\"utf-8\") as handle:\n"
    "        for record in runs:\n"
    "            if record[\"run_id\"] not in known_runs:\n"
    "                known_runs.add(record[\"run_id\"])\n"
    "                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + \"\\n\")\n"
    "    with open(paths[1], \"a\", encoding=\"utf-8\") as handle:\n"
    "        for record in observations:\n"
    "            if record[\"observation_id\"] not in known_obs:\n"
    "                known_obs.add(record[\"observation_id\"])\n"
    "                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + \"\\n\")\n"
    "    with open(paths[2], \"a\", encoding=\"utf-8\") as handle:\n"
    "        for record in events:\n"
    "            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + \"\\n\")\n"
    "\n"
    "\n"
    "def read(ledger_dir):\n"
    "    paths = [os.path.join(ledger_dir, name) for name in FILES]\n"
    "    return Ledger(runs=_read_file(paths[0]), observations=_read_file(paths[1]),\n"
    "                  events=_read_file(paths[2]))\n"
)


def setup_fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    base.mkdir(parents=True, exist_ok=True)
    path = base / "fact_ledger.py"
    path.write_text(FACT_LEDGER_SOURCE, encoding="utf-8")
    return load_module(str(path), "fact_ledger")


def evidence():
    return {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity_fact(entity_type, name):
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
        "evidence": evidence(),
    }


def attribute_fact(entity_type, name, attribute, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def relationship_fact(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(),
    }


CASE_KEY = "attribute|decision|case|material"


def build_ledger(fl, include_reopened):
    r1 = fl.run_id("s", "h", "m", "p", 1, "d1")
    r2 = fl.run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {"run_id": r1, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d1",
         "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": r2, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 2, "output_digest": "d2",
         "started_at": "2026-12-09T10:00:01Z"},
    ]

    a7 = entity_fact("person", "Cy")
    a7["entity_key"] = "entity|person|cyrus"
    a10 = relationship_fact("action_item", "Plan", "informs", "person", "Cyrus")
    a10["target_key"] = "entity|person|cy"

    specs = [
        (r1, entity_fact("risk", "Delay"), {}),
        (r1, attribute_fact("risk", "Delay", "cost", "5k"), {}),
        (r1, relationship_fact("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        (r2, relationship_fact("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        (r1, relationship_fact("action_item", "Plan", "raised_by", "person", "Bo"), {}),
        (r1, entity_fact("person", "Bo"), {}),
        (r1, a7, {"entity_key": "entity|person|cyrus"}),
        (r1, entity_fact("person", "Cyrus"), {}),
        (r2, entity_fact("person", "Cyrus"), {}),
        (r1, a10, {"target_key": "entity|person|cy"}),
        (r1, attribute_fact("decision", "Case", "material", "plastic"), {}),
        (r2, attribute_fact("decision", "Case", "material", "rubber"), {}),
    ]
    observations = []
    for run, fact, extra in specs:
        obs = {
            "observation_id": fl.observation_id(run, fact),
            "run_id": run,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs.update(extra)
        observations.append(obs)

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": did, "action": "opened",
         "actor": "rule:detector", "note": None, "value": None, "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": did, "action": "resolved",
         "actor": "person:reviewer", "note": None, "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if include_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": did, "action": "reopened",
             "actor": "rule:detector", "note": None, "value": None, "fingerprint": "metal|plastic"}
        )
    return fl.Ledger(runs=runs, observations=observations, events=events)


def run_detect(repo_root, include_reopened):
    fl = setup_fact_ledger(repo_root)
    ledger = build_ledger(fl, include_reopened)
    return discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )


def find_claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def find_value_conflict(detection, key):
    matches = [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == key
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_disc2_007_unstable_echo_suppression_and_reopened_resolution(tmp_path):
    detection = run_detect(tmp_path, include_reopened=True)
    discrepancies = field(detection, "discrepancies")

    unstable = [d for d in discrepancies if field(d, "kind") == "unstable"]
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]

    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert "attribute|risk|delay|cost" not in unstable_keys
    assert "relationship|action_item|plan|raised_by|person|bo" not in unstable_keys
    assert "relationship|action_item|plan|informs|person|cyrus" not in unstable_keys

    case = find_claim(detection, CASE_KEY)
    assert field(case, "current_value") == "plastic"

    conflict = find_value_conflict(detection, CASE_KEY)
    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    assert field(conflict, "discrepancy_id") == did
    assert field(conflict, "status") == "open"

    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == did] == []


def test_ac_disc2_007_without_reopened_resolution_stands(tmp_path):
    detection = run_detect(tmp_path, include_reopened=False)

    conflict = find_value_conflict(detection, CASE_KEY)
    assert field(conflict, "status") == "resolved"

    case = find_claim(detection, CASE_KEY)
    assert field(case, "current_value") == "rubber"