# hotdocs-criterion: sha256:642c82d66babdb940f5c468d7d8ea5edab84b32bee5e5933fb504f42ed53935a
import dataclasses
import hashlib
import importlib.util
import json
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


NOW = "2026-12-09T11:00:00Z"


# Local implementations of fact-ledger's documented key functions, so the
# test does not depend on locating fact-ledger at collection time.

def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        gen = next(
            (p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"),
            None,
        )
        candidates = []
        cwd_base = Path.cwd() / "gen" / "fact-ledger"
        if cwd_base.is_dir():
            candidates.append(cwd_base)
        if gen is not None:
            candidates.append(gen / "fact-ledger")
        for base in candidates:
            flat = base / "fact_ledger.py"
            pkg = base / "fact_ledger" / "__init__.py"
            path = flat if flat.is_file() else pkg
            if not path.is_file():
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        pass
    return _LocalLedger


def _evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(entity_type, name, attribute, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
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
        "evidence": _evidence(confidence),
    }


def rel_fact(entity_type, name, relation, target_type, target_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def make_run(content_hash, pass_no, started_at, digest):
    rid = run_id("s", content_hash, "m", "p", pass_no, digest)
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
    rid = run["run_id"]
    return {
        "observation_id": observation_id(rid, fact),
        "run_id": rid,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def build(include_o8=True):
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    obs = {}
    obs["o0"] = make_obs(r0, attr_fact("decision", "Case thickness", "value", "3 cm"))
    obs["o1"] = make_obs(r1, attr_fact("decision", "Case thickness", "value", "2.5 cm"))
    obs["o2"] = make_obs(r2, attr_fact("decision", "case thickness", "value", "2.5 cm"))
    obs["o3"] = make_obs(r1, entity_fact("action_item", "Write report"))
    obs["o4"] = make_obs(r1, attr_fact("decision", "Case thickness", "value", "2 cm"))
    obs["o5"] = make_obs(r1, rel_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
    obs["o6"] = make_obs(r2, rel_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
    obs["o7"] = make_obs(r1, entity_fact("risk", "Yellow", confidence=0.6))
    obs["o8"] = make_obs(r2, entity_fact("risk", "Yellow", confidence=0.6))
    names = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        names.append("o8")
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=[r1, r2, r0], observations=[obs[n] for n in names], events=[])
    return ledger, obs


CT_KEY = claim_key(attr_fact("decision", "Case thickness", "value", "x"))
WR_KEY = claim_key(entity_fact("action_item", "Write report"))
RL_KEY = claim_key(rel_fact("decision", "Remove LCD", "supersedes", "decision", "Basic LCD"))
YE_KEY = claim_key(entity_fact("risk", "Yellow"))


def test_ac_disc2_002_four_kinds():
    ledger, obs = build(include_o8=True)
    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, now=NOW)
    discs = list(field(detection, "discrepancies"))

    got = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert got == [
        ("value_conflict", "open", CT_KEY),
        ("unstable", "open", WR_KEY),
        ("superseded", "accepted", RL_KEY),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", CT_KEY)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != YE_KEY for d in discs)


def test_ac_disc2_002_without_o8_no_low_support_for_yellow():
    ledger, _ = build(include_o8=False)
    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, now=NOW)
    discs = list(field(detection, "discrepancies"))
    yellow = [field(d, "kind") for d in discs if field(d, "claim_key") == YE_KEY]
    assert "low_support" not in yellow
    assert "unstable" in yellow