# hotdocs-criterion: sha256:d809117b2b930f856833cf84e1da6cd294a00d35e6c25b5e988658e9b0fe38a7
import importlib.util
import sys

import pytest

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


FAKE_FACT_LEDGER = (
    "import dataclasses\n"
    "import hashlib\n"
    "import json\n"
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
    "    joined = '|'.join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])\n"
    "    return hashlib.sha256(joined.encode('utf-8')).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def observation_id(run_id, fact):\n"
    "    body = json.dumps(fact, sort_keys=True, separators=(',', ':'), ensure_ascii=False)\n"
    "    return hashlib.sha256((run_id + '|' + body).encode('utf-8')).hexdigest()[:16]\n"
    "\n"
    "\n"
    "def append(ledger_dir, runs, observations, events):\n"
    "    return None\n"
    "\n"
    "\n"
    "def read(ledger_dir):\n"
    "    return Ledger(runs=[], observations=[], events=[])\n"
)


@pytest.fixture
def env(tmp_path):
    saved = sys.modules.get("fact_ledger")
    base = tmp_path / "gen" / "fact-ledger"
    base.mkdir(parents=True)
    path = base / "fact_ledger.py"
    path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")
    fl = load_module(str(path), "fact_ledger")
    yield fl, str(tmp_path)
    if saved is not None:
        sys.modules["fact_ledger"] = saved
    else:
        sys.modules.pop("fact_ledger", None)


def run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def evidence(start, confidence):
    return {
        "source_id": "s",
        "location": {"start": start, "end": start + 1},
        "quote": "q",
        "confidence": confidence,
    }


def entity_fact(entity_type, name, start, confidence=0.9):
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
        "evidence": evidence(start, confidence),
    }


def attribute_fact(entity_type, name, attribute, value, start, confidence=0.9):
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
        "evidence": evidence(start, confidence),
    }


def relationship_fact(entity_type, name, relation, target_type, target_name, start, confidence=0.9):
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
        "evidence": evidence(start, confidence),
    }


def build_ledger(fl, include_o8=True):
    def obs(obs_id, run_id, fact):
        return {
            "observation_id": obs_id,
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    observations = [
        obs("o0", "r0", attribute_fact("decision", "Case thickness", "value", "3 cm", 0)),
        obs("o1", "r1", attribute_fact("decision", "Case thickness", "value", "2.5 cm", 10)),
        obs("o2", "r2", attribute_fact("decision", "case thickness", "value", "2.5 cm", 20)),
        obs("o3", "r1", entity_fact("action_item", "Write report", 30)),
        obs("o4", "r1", attribute_fact("decision", "Case thickness", "value", "2 cm", 40)),
        obs("o5", "r1", relationship_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD", 50)),
        obs("o6", "r2", relationship_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD", 60)),
        obs("o7", "r1", entity_fact("risk", "Yellow", 70, 0.6)),
    ]
    if include_o8:
        observations.append(obs("o8", "r2", entity_fact("risk", "Yellow", 80, 0.6)))
    runs = [
        run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
        run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
    ]
    return fl.Ledger(runs=runs, observations=observations, events=[])


def keys(fl):
    ct = fl.claim_key({"kind": "attribute", "entity_type": "decision",
                       "entity_name": "Case thickness", "attribute": "value"})
    wr = fl.claim_key({"kind": "entity", "entity_type": "action_item", "entity_name": "Write report"})
    rl = fl.claim_key({"kind": "relationship", "entity_type": "decision", "entity_name": "Remove LCD",
                       "relation": "supersedes", "target_type": "decision", "target_name": "Basic LCD"})
    yellow = fl.claim_key({"kind": "entity", "entity_type": "risk", "entity_name": "Yellow"})
    return ct, wr, rl, yellow


def detect(ledger, repo_root):
    return discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=repo_root
    )


def test_discrepancy_kinds_values_and_checks(env):
    fl, repo_root = env
    ct_key, wr_key, rl_key, yellow_key = keys(fl)
    result = detect(build_ledger(fl), repo_root)
    discs = list(field(result, "discrepancies"))

    summary = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert summary == [
        ("value_conflict", "open", ct_key),
        ("unstable", "open", wr_key),
        ("superseded", "accepted", rl_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == ["o1", "o2", "o4"]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", ct_key)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != yellow_key for d in discs)


def test_yellow_without_o8_is_unstable_not_low_support(env):
    fl, repo_root = env
    _, _, _, yellow_key = keys(fl)
    result = detect(build_ledger(fl, include_o8=False), repo_root)
    discs = list(field(result, "discrepancies"))
    yellow = [d for d in discs if field(d, "claim_key") == yellow_key]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert any(field(d, "kind") == "unstable" for d in yellow)