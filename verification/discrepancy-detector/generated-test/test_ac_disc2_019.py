# hotdocs-criterion: sha256:3708c170cfcd2183c8e59083fc5469a9511634320e1156b1d77f95edae77d06b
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


NOW = "2026-12-20T11:00:00Z"
STARTED = "2026-12-20T10:00:00Z"


def _fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "organization",
        "entity_name": "Acme",
        "attribute": "revenue",
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def _run(fl, source_id, content_hash):
    rid = fl.run_id(source_id, content_hash, "m", "p", 1, "d-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + source_id,
        "started_at": STARTED,
    }


def _obs(fl, run, value, message_id):
    fact = _fact(run["source_id"], value)
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _build(with_third=False):
    fl = _fact_ledger()
    r1 = _run(fl, "pm.eml", "h1")
    r2 = _run(fl, "ceo.eml", "h2")
    runs = [r1, r2]
    obs = [_obs(fl, r1, "8M", "m1"), _obs(fl, r2, "50M", "c1")]
    current = {"pm.eml": "h1", "ceo.eml": "h2"}
    if with_third:
        r3 = _run(fl, "ceo2.eml", "h3")
        runs.append(r3)
        obs.append(_obs(fl, r3, "8M", "c2"))
        current["ceo2.eml"] = "h3"
    ledger = fl.Ledger(runs=runs, observations=obs, events=[])
    key = fl.claim_key(_fact("pm.eml", "8M"))
    return ledger, current, key


def _detect(tmp_path, said, with_third=False):
    ledger, current, key = _build(with_third)
    det = discrepancy_detector.detect(ledger, current, now=NOW, said=said, repo_root=str(tmp_path))
    claims = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    discs = [d for d in field(det, "discrepancies") if field(d, "claim_key") == key]
    return claims[0], discs


def _kinds(discs):
    return [(field(d, "kind"), field(d, "status")) for d in discs]


FIRST_SAID = {
    "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
    "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
}


def test_different_speakers_give_value_conflict(tmp_path):
    claim, discs = _detect(tmp_path, FIRST_SAID)
    assert str(field(claim, "current_value")).casefold() == "8m"
    assert not any(field(d, "kind") == "superseded" for d in discs)
    vc = [d for d in discs if field(d, "kind") == "value_conflict"]
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert [str(v).casefold() for v in field(vc[0], "values")] == ["50m", "8m"]
    expected = (
        "Different speakers give different values: 8M (pm.eml, 2024-03-09) and 50M (ceo.eml, 2024-03-02). "
        "Showing the newest. It may have changed, one may be wrong, or they may be about different things."
    )
    assert field(vc[0], "suggested_check").casefold() == expected.casefold()


def test_same_speaker_is_a_change(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    claim, discs = _detect(tmp_path, said)
    kinds = _kinds(discs)
    assert ("superseded", "accepted") in kinds
    assert not any(k == "value_conflict" for k, _ in kinds)
    assert str(field(claim, "current_value")).casefold() == "8m"


def test_statement_without_speaker_is_never_a_change(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    claim, discs = _detect(tmp_path, said)
    assert ("value_conflict", "open") in _kinds(discs)


def test_both_speakers_none(tmp_path):
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    claim, discs = _detect(tmp_path, said)
    assert ("value_conflict", "open") in _kinds(discs)
    assert str(field(claim, "current_value")).casefold() == "8m"


def test_own_later_statement_agrees_with_newest(tmp_path):
    said = dict(FIRST_SAID)
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    claim, discs = _detect(tmp_path, said, with_third=True)
    kinds = _kinds(discs)
    assert not any(k == "value_conflict" for k, _ in kinds)
    assert ("superseded", "accepted") in kinds
    assert str(field(claim, "current_value")).casefold() == "8m"