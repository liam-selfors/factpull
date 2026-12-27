# hotdocs-criterion: sha256:1840dcb60863d89527dc8063b578bcea4df4f1956f2697220e4c16891c565e5f
import hashlib
import json

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(content_hash, pass_no, digest):
    return _sha16("|".join(["s", content_hash, "m", "p", str(pass_no), digest]))


def _observation_id(run_id, fact):
    return _sha16(
        run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _evidence(quote="q", confidence=0.9):
    return {"source_id": "s", "location": None, "quote": quote, "confidence": confidence}


def _entity(entity_type, name, quote="q"):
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
        "evidence": _evidence(quote),
    }


def _attribute(entity_type, name, attribute, value, quote="q"):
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
        "evidence": _evidence(quote),
    }


def _run(name, content_hash, pass_no, started_at):
    rid = _run_id(content_hash, pass_no, "digest-" + name)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + name,
        "started_at": started_at,
    }


def _build():
    runs = {
        "p0": _run("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        "p1": _run("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        "p2": _run("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        "c1": _run("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        "c2": _run("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    }
    specs = [
        ("k0", "p0", _entity("risk", "Ancient")),
        ("k1", "p1", _entity("risk", "Over budget", quote="point three")),
        ("k2", "p2", _entity("risk", "Over budget", quote="point three")),
        ("k3", "p1", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k4", "p2", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k5", "p1", _entity("decision", "Half seen")),
        ("k6", "p1", _entity("decision", "Kept")),
        ("k7", "p2", _entity("decision", "Kept")),
        ("k8", "c1", _entity("decision", "Kept")),
        ("k9", "c2", _entity("decision", "Kept")),
        ("k10", "c1", _attribute("decision", "Case", "material", "rubber")),
        ("k11", "c2", _attribute("decision", "Case", "material", "plastic")),
    ]
    observations = []
    ids = {}
    for name, run_name, fact in specs:
        rid = runs[run_name]["run_id"]
        oid = _observation_id(rid, fact)
        ids[name] = oid
        observations.append(
            {
                "observation_id": oid,
                "run_id": rid,
                "claim_key": _claim_key(fact),
                "fact": fact,
                "message_id": None,
            }
        )
    run_list = [runs[n] for n in ("p0", "p1", "p2", "c1", "c2")]
    return run_list, observations, ids


def _make_ledger(tmp_path, run_list, observations):
    # Build a real fact-ledger Ledger through its own reader, so the class is the dependency's.
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()
    with open(ledger_dir / "runs.jsonl", "w", encoding="utf-8") as f:
        for r in run_list:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    with open(ledger_dir / "observations.jsonl", "w", encoding="utf-8") as f:
        for o in observations:
            f.write(json.dumps(o, ensure_ascii=False, sort_keys=True) + "\n")
    with open(ledger_dir / "audit.jsonl", "w", encoding="utf-8") as f:
        pass
    return ledger_dir


def _load_fact_ledger():
    import importlib.util
    import sys
    from pathlib import Path

    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = module
    spec.loader.exec_module(module)
    return module


def test_ac_disc2_008_dropped_claims_and_value_conflict(tmp_path):
    run_list, observations, ids = _build()
    fact_ledger = _load_fact_ledger()
    ledger_dir = _make_ledger(tmp_path, run_list, observations)
    ledger = fact_ledger.read(str(ledger_dir))
    assert len(field(ledger, "events")) == 0

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(repo_root)
    )

    claims = field(detection, "claims")
    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    expected_third = discrepancy_detector.Claim(
        claim_key="entity|risk|over budget",
        kind="entity",
        entity_type="risk",
        entity_name="Over budget",
        subject=None,
        target_name=None,
        current_value="true",
        support=0,
        runs=2,
        first_seen="2026-12-09T09:00:00Z",
        last_seen="2026-12-09T09:00:01Z",
    )
    assert claims[2] == expected_third

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case_claim = claims[1]
    assert field(case_claim, "entity_name") == "Case"
    assert field(case_claim, "current_value") == "plastic"

    discrepancies = field(detection, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [ids["k1"], ids["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        "Seen in every pass of the previous version of s but in none of the current one. "
        'Check whether "point three" was removed or missed.'
    )