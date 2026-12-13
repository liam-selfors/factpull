# hotdocs-criterion: sha256:a3d3d0085e7463ad51fc8758e10e6789aabcbfef45d373e1859ee1d7beca268f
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


def _load_fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _expected_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def _fact(kind, entity_type, entity_name, source_id, quote="q", confidence=0.9,
          attribute=None, value=None, value_type=None, target_type=None,
          target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": quote,
            "confidence": confidence,
        },
    }


def _run(fl, source_id, content_hash, pass_no, started_at):
    digest = "d-" + source_id + "-" + str(pass_no)
    return {
        "run_id": fl.run_id(source_id, content_hash, "m", "p", pass_no, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_006_low_support_only(tmp_path):
    fl = _load_fact_ledger()

    r1 = _run(fl, "s", "h", 1, "2026-12-09T10:00:00Z")
    r2 = _run(fl, "s", "h", 2, "2026-12-09T10:00:01Z")
    ru = _run(fl, "u", "hu", 1, "2026-12-09T10:00:00Z")

    def rel(run):
        return _fact("relationship", "action_item", "Report", run["source_id"],
                     relation="owned_by", target_type="person", target_name="Ada")

    def ent_ship(run, quote):
        return _fact("entity", "decision", "Ship", run["source_id"], quote=quote)

    def attr(run):
        return _fact("attribute", "decision", "Case", run["source_id"],
                     attribute="thickness", value="3 cm", value_type="string")

    p1 = _obs(fl, r1, rel(r1))
    p2 = _obs(fl, r2, rel(r2))
    p3 = _obs(fl, r1, ent_ship(r1, "Ada said ship"))
    p4 = _obs(fl, r2, ent_ship(r2, "ship it"))
    p5 = _obs(fl, r1, attr(r1))
    p6 = _obs(fl, r2, attr(r2))
    q1 = _obs(fl, ru, _fact("entity", "risk", "Weak", "u", quote="w", confidence=0.6))
    q2 = _obs(fl, ru, _fact("entity", "risk", "Strong", "u", quote="q", confidence=0.9))

    assert q1["claim_key"] == "entity|risk|weak"
    assert p5["claim_key"] == "attribute|decision|case|thickness"

    ledger = fl.Ledger(
        runs=[r1, r2, ru],
        observations=[p1, p2, p3, p4, p5, p6, q1, q2],
        events=[],
    )
    current = {"s": "h", "u": "hu"}
    now = "2026-12-09T11:00:00Z"

    detection = discrepancy_detector.detect(ledger, current, now=now, repo_root=str(tmp_path))

    expected_did = _expected_id("low_support", "entity|risk|weak")
    assert discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak") == expected_did

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 1
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_did
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == 'One weak sighting (confidence 0.6). Confirm "w" in u.'
    assert field(d, "opened_at") == now

    if not isinstance(d, dict):
        expected = discrepancy_detector.Discrepancy(
            discrepancy_id=expected_did,
            kind="low_support",
            claim_key="entity|risk|weak",
            status="open",
            values=["true"],
            observation_ids=[q1["observation_id"]],
            source_ids=["u"],
            suggested_check='One weak sighting (confidence 0.6). Confirm "w" in u.',
            opened_at=now,
        )
        assert d == expected

    values = [v for v in field(detection, "values")
              if field(v, "claim_key") == "attribute|decision|case|thickness"]
    assert len(values) == 1
    cv = values[0]
    assert field(cv, "claim_key") == "attribute|decision|case|thickness"
    assert field(cv, "value") == "3 cm"
    assert field(cv, "observations") == 2
    assert field(cv, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(cv, "last_seen") == "2026-12-09T10:00:01Z"

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "action") == "opened"
    assert field(ev, "discrepancy_id") == expected_did