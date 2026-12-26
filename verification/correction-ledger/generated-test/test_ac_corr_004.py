# hotdocs-criterion: sha256:db0f0f4b8732f2e48a60a728f39d000dfdf39433b6909906e79f36f31242ef5a
"""AC-CORR-004: apply compares stated values and correction values as values."""

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

import correction_ledger


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FACT_LEDGER_SRC = "\n".join([
    "import dataclasses",
    "import hashlib",
    "import json",
    "import os",
    "",
    "FILES = ('runs.jsonl', 'observations.jsonl', 'audit.jsonl')",
    "",
    "",
    "class LedgerError(Exception):",
    "    pass",
    "",
    "",
    "@dataclasses.dataclass(eq=True)",
    "class Ledger:",
    "    runs: list",
    "    observations: list",
    "    events: list",
    "",
    "",
    "def normalize(text):",
    "    if text is None:",
    "        return ''",
    "    return ' '.join(str(text).casefold().split())",
    "",
    "",
    "def claim_key(fact):",
    "    kind = fact['kind']",
    "    if kind == 'entity':",
    "        parts = ['entity', fact['entity_type'], normalize(fact['entity_name'])]",
    "    elif kind == 'attribute':",
    "        parts = ['attribute', fact['entity_type'], normalize(fact['entity_name']), normalize(fact['attribute'])]",
    "    else:",
    "        parts = ['relationship', fact['entity_type'], normalize(fact['entity_name']),",
    "                 normalize(fact['relation']), fact['target_type'], normalize(fact['target_name'])]",
    "    return '|'.join(parts)",
    "",
    "",
    "def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):",
    "    text = '|'.join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])",
    "    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]",
    "",
    "",
    "def observation_id(run_id, fact):",
    "    text = run_id + '|' + json.dumps(fact, sort_keys=True, separators=(',', ':'), ensure_ascii=False)",
    "    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]",
    "",
    "",
    "def append(ledger_dir, runs, observations, events):",
    "    os.makedirs(ledger_dir, exist_ok=True)",
    "    for name, recs in zip(FILES, (runs, observations, events)):",
    "        with open(os.path.join(ledger_dir, name), 'a', encoding='utf-8') as fh:",
    "            for r in recs:",
    "                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\\n')",
    "",
    "",
    "def read(ledger_dir):",
    "    out = []",
    "    for name in FILES:",
    "        path = os.path.join(ledger_dir, name)",
    "        recs = []",
    "        if os.path.exists(path):",
    "            with open(path, encoding='utf-8') as fh:",
    "                for i, line in enumerate(fh, 1):",
    "                    if not line.strip():",
    "                        continue",
    "                    try:",
    "                        obj = json.loads(line)",
    "                    except ValueError:",
    "                        raise LedgerError(name + ' line ' + str(i))",
    "                    if not isinstance(obj, dict):",
    "                        raise LedgerError(name + ' line ' + str(i))",
    "                    recs.append(obj)",
    "        out.append(recs)",
    "    return Ledger(runs=out[0], observations=out[1], events=out[2])",
    "",
])

DETECTOR_SRC = "\n".join([
    "import hashlib",
    "import re",
    "",
    "VALUE_KINDS = ('value_conflict', 'superseded', 'low_support')",
    "KINDS = ('unstable', 'value_conflict', 'superseded', 'low_support', 'dropped', 'contradiction',",
    "         'cross_source', 'correction_conflict')",
    "MONTHS = {}",
    "",
    "_GROUPED = re.compile('([$\\u20ac\\u00a3]?)(-?[1-9]\\\\d{0,2}(?:,\\\\d{3})+(?:\\\\.\\\\d+)?)')",
    "",
    "",
    "def discrepancy_id(kind, claim_key):",
    "    return hashlib.sha256((kind + '|' + claim_key).encode('utf-8')).hexdigest()[:16]",
    "",
    "",
    "def canonical(text):",
    "    m = _GROUPED.fullmatch(text)",
    "    if m:",
    "        return m.group(1) + m.group(2).replace(',', '')",
    "    return text",
    "",
])


SOURCE = "b.eml"
HASH = "a" * 64
CURRENT = {SOURCE: HASH}


@pytest.fixture
def env(tmp_path):
    repo_root = tmp_path / "repo"
    fl_dir = repo_root / "gen" / "fact-ledger"
    dd_dir = repo_root / "gen" / "discrepancy-detector"
    fl_dir.mkdir(parents=True)
    dd_dir.mkdir(parents=True)
    (fl_dir / "fact_ledger.py").write_text(FACT_LEDGER_SRC, encoding="utf-8")
    (dd_dir / "discrepancy_detector.py").write_text(DETECTOR_SRC, encoding="utf-8")
    saved = {k: sys.modules.get(k) for k in ("fact_ledger", "discrepancy_detector")}
    fl = load_module(str(fl_dir / "fact_ledger.py"), "fact_ledger")
    load_module(str(dd_dir / "discrepancy_detector.py"), "discrepancy_detector")
    try:
        yield fl, str(repo_root)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def make_fact(value):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "amount",
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": SOURCE,
            "location": {"row": None, "column": None, "pointer": None, "start": 0, "end": 30, "page": None},
            "quote": "The Alder contract is " + value + ".",
            "confidence": 0.9,
        },
    }


def make_ledger(fl, ob_value):
    run = {
        "run_id": "r1",
        "kind": "extract",
        "source_id": SOURCE,
        "content_hash": HASH,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-01T00:00:00Z",
    }
    fact = make_fact(ob_value)
    ob = {
        "observation_id": "o1",
        "run_id": "r1",
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": "m2",
        "claim_id": "c1",
    }
    return fl.Ledger(runs=[run], observations=[ob], events=[]), ob


def make_target(stated_value="10,000"):
    return {
        "kind": "statement",
        "source_id": SOURCE,
        "claim_id": "c1",
        "message_id": "m2",
        "stated_value": stated_value,
        "quote": "The Alder contract is 10,000.",
    }


def make_c(stated_value="10,000"):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "target": make_target(stated_value),
        "value": "1000",
    }


def status_of(applied, cid):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == cid]
    assert len(rows) == 1, rows
    return rows[0]


def run_apply(ledger, records, repo_root):
    return correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=repo_root)


def test_applied_with_copy_holding_new_value_and_stated_value(env):
    fl, repo_root = env
    ledger, ob = make_ledger(fl, "10,000")
    before = copy.deepcopy(ledger)
    applied = run_apply(ledger, [make_c()], repo_root)
    assert field(status_of(applied, "x1"), "status") == "applied"
    obs = list(field(applied, "observations"))
    corrected = [o for o in obs if o.get("correction_id") == "x1"]
    assert len(corrected) == 1, obs
    got = corrected[0]
    assert got["fact"]["value"] == "1000"
    assert got["stated_value"] == "10,000"
    assert got["claim_id"] == "c1"
    assert got["message_id"] == "m2"
    assert got["fact"]["entity_name"] == "Alder"
    assert ledger == before


def test_stated_value_written_plainly_still_matches(env):
    fl, repo_root = env
    ledger, _ = make_ledger(fl, "10,000")
    applied = run_apply(ledger, [make_c(stated_value="10000")], repo_root)
    assert field(status_of(applied, "x1"), "status") == "applied"


def test_source_now_agrees_with_separator(env):
    fl, repo_root = env
    ledger, ob = make_ledger(fl, "1,000")
    ob_before = copy.deepcopy(ob)
    applied = run_apply(ledger, [make_c()], repo_root)
    row = status_of(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_agrees"
    obs = list(field(applied, "observations"))
    assert ob_before in obs
    assert not any(o.get("correction_id") == "x1" for o in obs)


def test_source_now_states_other_value(env):
    fl, repo_root = env
    ledger, _ = make_ledger(fl, "12,000")
    applied = run_apply(ledger, [make_c()], repo_root)
    row = status_of(applied, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"


def test_equal_values_differently_written_are_not_disputed(env):
    fl, repo_root = env
    ledger, _ = make_ledger(fl, "10,000")
    c = make_c()
    target = make_target()
    mia_id = correction_ledger.correction_id(target, "source_wrong", "1,000", "person:mia")
    mia = {
        "correction_id": mia_id,
        "at": "2026-12-26T11:00:00Z",
        "action": "corrected",
        "actor": "person:mia",
        "note": "checked the invoice too",
        "verb": "source_wrong",
        "target": target,
        "value": "1,000",
    }
    applied = run_apply(ledger, [c, mia], repo_root)
    assert field(status_of(applied, "x1"), "status") != "disputed"
    assert field(status_of(applied, mia_id), "status") != "disputed"
    assert list(field(applied, "disputes")) == []