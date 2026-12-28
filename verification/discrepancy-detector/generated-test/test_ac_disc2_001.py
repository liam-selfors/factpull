# hotdocs-criterion: sha256:938bd093c2e0c7cf3fbca2f5e91bb79fdafb78648488357ae6ad57970d97e670
import dataclasses
import hashlib
import importlib.util
import json
import os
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


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _find_fact_ledger_path(gen):
    candidates = []
    candidates.append(Path(os.getcwd()) / "gen" / "fact-ledger")
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_fact_ledger(gen):
    path = _find_fact_ledger_path(gen)
    if path is None:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value):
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
        "evidence": evidence(),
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


def rel_fact():
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": evidence(),
    }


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


def test_ac_disc2_001_claims_values_and_current_value():
    gen = _find_gen()
    fl = _load_fact_ledger(gen)

    claim_key = getattr(fl, "claim_key", None) or _claim_key
    observation_id = getattr(fl, "observation_id", None) or _observation_id
    ledger_cls = getattr(fl, "Ledger", None) or _LocalLedger

    def obs(run_id, fact):
        return {
            "observation_id": observation_id(run_id, fact),
            "run_id": run_id,
            "claim_key": claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    runs = [
        run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]
    o0 = obs("r0", attr_fact("Case thickness", "3 cm"))
    o1 = obs("r1", attr_fact("Case thickness", "2.5 cm"))
    o2 = obs("r2", attr_fact("case thickness", "2.5 cm"))
    o3 = obs("r1", entity_fact("action_item", "Write report"))
    o4 = obs("r1", attr_fact("Case thickness", "2 cm"))
    o5 = obs("r1", rel_fact())
    o6 = obs("r2", rel_fact())
    o7 = obs("r1", entity_fact("risk", "Yellow", 0.6))
    o8 = obs("r2", entity_fact("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    ledger = ledger_cls(runs=runs, observations=observations, events=[])

    kwargs = {"now": "2026-12-09T11:00:00Z"}
    if gen is not None and not (Path(os.getcwd()) / "gen" / "fact-ledger").is_dir():
        kwargs["repo_root"] = str(gen.parent)
    result = discrepancy_detector.detect(ledger, {"s": "h1"}, **kwargs)

    claims = field(result, "claims")
    keys = [field(c, "claim_key") for c in claims]
    assert keys == [o1["claim_key"], o3["claim_key"], o5["claim_key"], o7["claim_key"]]

    ct = claims[0]
    assert field(ct, "entity_name") == "Case thickness"
    assert field(ct, "subject") == "value"
    assert field(ct, "support") == 2
    assert field(ct, "runs") == 2
    assert field(ct, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(ct, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(ct, "current_value") == "2 cm"

    ct_values = [v for v in field(result, "values") if field(v, "claim_key") == o1["claim_key"]]
    assert [(field(v, "value"), field(v, "observations")) for v in ct_values] == [
        ("3 cm", 1),
        ("2.5 cm", 2),
        ("2 cm", 1),
    ]

    wr = claims[1]
    assert field(wr, "entity_name") == "Write report"
    assert field(wr, "support") == 1
    assert field(wr, "runs") == 2