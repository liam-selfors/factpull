# hotdocs-criterion: sha256:72b4706f5c4befdda9e3dac79cfa76a6fb847fb85c03a28706ef21fd602e47de
"""AC-CID-007: Jaccard boundary at 0.5, and ties broken by ledger order."""

import dataclasses
import importlib.util
import re
import sys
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def _claim_key(fact):
    return "|".join(["entity", fact["entity_type"], _normalize(fact["entity_name"])])


def _fact_ledger_path():
    candidates = [Path.cwd() / "gen" / "fact-ledger"]
    try:
        here = Path(claim_identity.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
    except Exception:
        pass
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    try:
        path = _fact_ledger_path()
        if path is None:
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing.Ledger
        module = load_module(str(path), "fact_ledger")
        return module.Ledger
    except Exception:
        return _LocalLedger


def _run(run_id):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _fact(name, start=0, end=5):
    return {
        "kind": "entity",
        "entity_type": "project",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": name,
            "confidence": 1.0,
        },
    }


def _obs(obs_id, run_id, name, start=0, end=5):
    fact = _fact(name, start, end)
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _ledger(observations):
    order = {"r1": 0, "r2": 1, "r3": 2}
    run_ids = sorted({o["run_id"] for o in observations}, key=lambda r: order[r])
    cls = _ledger_class()
    return cls(runs=[_run(r) for r in run_ids], observations=list(observations), events=[])


_counter = [0]


def _assign(tmp_path, observations):
    _counter[0] += 1
    d = tmp_path / ("ledger" + str(_counter[0]))
    d.mkdir()
    return claim_identity.assign(_ledger(observations), str(d))


def _ids(result):
    return field(result, "ids")


def _record_for(result, obs_id):
    found = [r for r in field(result, "joins") if field(r, "observation_id") == obs_id]
    assert len(found) == 1, found
    return found[0]


def test_twice_the_words_still_matches(tmp_path):
    result = _assign(
        tmp_path,
        [_obs("o1", "r1", "alpha budget"), _obs("o2", "r2", "alpha budget review plan")],
    )
    ids = _ids(result)
    assert ids["o2"] == ids["o1"]


def test_half_the_words_still_matches(tmp_path):
    result = _assign(
        tmp_path,
        [_obs("o1", "r1", "alpha budget review plan"), _obs("o2", "r2", "alpha budget")],
    )
    ids = _ids(result)
    assert ids["o2"] == ids["o1"]


def test_jaccard_below_half_starts_new_id(tmp_path):
    result = _assign(
        tmp_path,
        [_obs("o1", "r1", "alpha budget"), _obs("o2", "r2", "alpha budget review plan item")],
    )
    ids = _ids(result)
    assert ids["o2"] != ids["o1"]
    assert ids["o2"] == claim_identity.claim_id("o2")


def test_one_differing_word_each_side_matches(tmp_path):
    result = _assign(
        tmp_path,
        [_obs("o1", "r1", "north alpha budget"), _obs("o2", "r2", "south alpha budget")],
    )
    ids = _ids(result)
    assert ids["o2"] == ids["o1"]


def _tie_ledger_observations():
    return [
        _obs("o1", "r1", "alpha budget", 0, 5),
        _obs("o2", "r2", "alpha budget", 10, 15),
        _obs("o3", "r3", "alpha budget plan", 0, 15),
    ]


def test_matched_is_first_in_ledger_order_among_equal_scores(tmp_path):
    first = _assign(tmp_path, _tie_ledger_observations())
    ids = _ids(first)
    assert ids["o2"] == ids["o1"]
    assert ids["o3"] == ids["o1"]
    rec = _record_for(first, "o3")
    assert field(rec, "rule") == "match"
    assert field(rec, "matched") == "o1"
    assert field(rec, "claim_id") == ids["o1"]

    second = _assign(tmp_path, _tie_ledger_observations())
    rec2 = _record_for(second, "o3")
    for name in ("observation_id", "claim_id", "claim_key", "rule", "matched"):
        assert field(rec2, name) == field(rec, name)
    assert _ids(second) == ids


def test_tie_between_ids_goes_to_first_in_ledger(tmp_path):
    p1 = _obs("p1", "r1", "kiwi")
    p2 = _obs("p2", "r1", "mango")
    q1 = _obs("q1", "r2", "kiwi mango")

    a = _assign(tmp_path, [p1, p2, q1])
    ids_a = _ids(a)
    assert ids_a["p1"] != ids_a["p2"]
    assert ids_a["q1"] == ids_a["p1"]
    assert field(_record_for(a, "q1"), "matched") == "p1"

    b = _assign(tmp_path, [p2, p1, q1])
    ids_b = _ids(b)
    assert ids_b["p1"] != ids_b["p2"]
    assert ids_b["q1"] == ids_b["p2"]
    assert field(_record_for(b, "q1"), "matched") == "p2"