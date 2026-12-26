# hotdocs-criterion: sha256:35e9ecebc59fcb94808c8497824ce92c64510df7c9d2a4fc3d11762c38321924
"""AC-CID-007: Jaccard boundary at 0.5, ties among equal scores, and order stability."""

import dataclasses
import importlib.util
import json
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


_LEDGER_CLASS = []


def _ledger_class():
    if _LEDGER_CLASS:
        return _LEDGER_CLASS[0]
    cls = None
    try:
        gen = None
        for p in Path(claim_identity.__file__).resolve().parents:
            if p.name == "gen":
                gen = p
                break
        if gen is not None:
            base = gen / "fact-ledger"
            flat = base / "fact_ledger.py"
            path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
            if path.is_file():
                existing = sys.modules.get("fact_ledger")
                module = None
                if existing is not None and getattr(existing, "__file__", None):
                    try:
                        if Path(existing.__file__).resolve() == path.resolve():
                            module = existing
                    except OSError:
                        module = None
                if module is None:
                    module = load_module(str(path), "fact_ledger")
                cls = getattr(module, "Ledger", None)
    except Exception:
        cls = None
    if cls is None:
        cls = _LocalLedger
    _LEDGER_CLASS.append(cls)
    return cls


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(["entity", fact["entity_type"], _normalize(fact["entity_name"])])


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
            "confidence": 0.9,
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
    run_ids = []
    for o in observations:
        if o["run_id"] not in run_ids:
            run_ids.append(o["run_id"])
    order = {"r1": 0, "r2": 1, "r3": 2}
    run_ids.sort(key=lambda r: order[r])
    cls = _ledger_class()
    return cls(
        runs=[_run(r) for r in run_ids],
        observations=list(observations),
        events=[],
    )


_counter = [0]


def _assign(tmp_path, observations):
    _counter[0] += 1
    ledger_dir = tmp_path / ("ledger" + str(_counter[0]))
    ledger_dir.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir(exist_ok=True)
    result = claim_identity.assign(_ledger(observations), str(ledger_dir), repo_root=str(repo_root))
    return result, ledger_dir


def _file_records(ledger_dir):
    path = ledger_dir / claim_identity.FILE
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _record(records, obs_id):
    found = [r for r in records if field(r, "observation_id") == obs_id]
    assert len(found) == 1, found
    return found[0]


def test_twice_the_words_still_matches(tmp_path):
    result, _ = _assign(tmp_path, [
        _obs("o1", "r1", "alpha budget"),
        _obs("o2", "r2", "alpha budget review plan"),
    ])
    ids = field(result, "ids")
    assert ids["o2"] == ids["o1"]


def test_half_the_words_matches(tmp_path):
    result, _ = _assign(tmp_path, [
        _obs("o1", "r1", "alpha budget review plan"),
        _obs("o2", "r2", "alpha budget"),
    ])
    ids = field(result, "ids")
    assert ids["o2"] == ids["o1"]


def test_below_half_starts_new_id(tmp_path):
    result, _ = _assign(tmp_path, [
        _obs("o1", "r1", "alpha budget"),
        _obs("o2", "r2", "alpha budget review plan item"),
    ])
    ids = field(result, "ids")
    assert ids["o2"] != ids["o1"]
    assert ids["o2"] == claim_identity.claim_id("o2")


def test_different_words_jaccard_half_matches(tmp_path):
    result, _ = _assign(tmp_path, [
        _obs("o1", "r1", "north alpha budget"),
        _obs("o2", "r2", "south alpha budget"),
    ])
    ids = field(result, "ids")
    assert ids["o2"] == ids["o1"]


def _tie_ledger():
    return [
        _obs("o1", "r1", "alpha budget", 0, 5),
        _obs("o2", "r2", "alpha budget", 10, 15),
        _obs("o3", "r3", "alpha budget plan", 0, 15),
    ]


def test_equal_scores_match_first_in_ledger_order(tmp_path):
    result, ledger_dir = _assign(tmp_path, _tie_ledger())
    ids = field(result, "ids")
    assert ids["o2"] == ids["o1"]
    assert ids["o3"] == ids["o1"]

    joins = field(result, "joins")
    rec = _record(joins, "o3")
    assert field(rec, "rule") == "match"
    assert field(rec, "matched") == "o1"

    file_rec = _record(_file_records(ledger_dir), "o3")
    assert file_rec["rule"] == "match"
    assert file_rec["matched"] == "o1"

    result2, ledger_dir2 = _assign(tmp_path, _tie_ledger())
    assert _record(_file_records(ledger_dir2), "o3") == file_rec
    rec2 = _record(field(result2, "joins"), "o3")
    assert field(rec2, "rule") == "match"
    assert field(rec2, "matched") == "o1"
    assert field(rec2, "claim_id") == field(rec, "claim_id")
    assert result2 == result


def test_tie_between_ids_follows_ledger_order(tmp_path):
    p1 = _obs("p1", "r1", "kiwi")
    p2 = _obs("p2", "r1", "mango")
    q1 = _obs("q1", "r2", "kiwi mango")

    result_a, _ = _assign(tmp_path, [p1, p2, q1])
    ids_a = field(result_a, "ids")
    assert ids_a["p1"] != ids_a["p2"]
    assert ids_a["q1"] == ids_a["p1"]

    result_b, _ = _assign(tmp_path, [p2, p1, q1])
    ids_b = field(result_b, "ids")
    assert ids_b["p1"] != ids_b["p2"]
    assert ids_b["q1"] == ids_b["p2"]