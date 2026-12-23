# hotdocs-criterion: sha256:583d0169c7831bd613b099abd7d519525a36bcf90a88cd3c20667497cab180d5
"""AC-CID-002: score() on the hand-checked claim joins fixture (R-CID-001).

When the repository's examples/fixtures/claim-joins.json is reachable (the
parent of the gen directory holding claim_identity.py, or any directory above
the module, this test file or the working directory), the test scores every
pair of that file and asserts the criterion's Then clause exactly.

When the module has been copied somewhere without that repository around it,
the test builds a small stand-in fixture with the same shape and the same
numbered roles (pairs 2, 16 and 24 must score 0, pair 19 must score 2, every
correct pair must reach MIN_SCORE), scoring it against a faked fact-ledger
written under a temporary repo_root.
"""

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

import claim_identity

FIXTURE_PARTS = ("examples", "fixtures", "claim-joins.json")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# --------------------------------------------------------------------------
# Locating the real fixture
# --------------------------------------------------------------------------

def _candidate_roots():
    seen = []

    def add(p):
        try:
            p = Path(p).resolve()
        except OSError:
            return
        if p not in seen:
            seen.append(p)

    module_path = Path(claim_identity.__file__).resolve()
    for p in module_path.parents:
        if p.name == "gen":
            add(p.parent)
            break
    for p in module_path.parents:
        add(p)
    here = Path(__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            add(p.parent)
    for p in here.parents:
        add(p)
    cwd = Path(os.getcwd()).resolve()
    add(cwd)
    for p in cwd.parents:
        add(p)
    return seen


def _real_repo_root():
    for root in _candidate_roots():
        if root.joinpath(*FIXTURE_PARTS).is_file():
            return root
    return None


# --------------------------------------------------------------------------
# Stand-in fact-ledger (documented signatures and return shapes)
# --------------------------------------------------------------------------

FAKE_FACT_LEDGER = r'''
import hashlib
import json
import os
import re
from dataclasses import dataclass, field as _field

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


class LedgerError(Exception):
    pass


@dataclass(eq=True)
class Ledger:
    runs: list = _field(default_factory=list)
    observations: list = _field(default_factory=list)
    events: list = _field(default_factory=list)


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read_file(path):
    records = []
    if not os.path.exists(path):
        return records
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                raise LedgerError(path + " line " + str(n) + ": not a JSON object")
            if not isinstance(record, dict):
                raise LedgerError(path + " line " + str(n) + ": not a JSON object")
            records.append(record)
    return records


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    for name in FILES:
        p = os.path.join(ledger_dir, name)
        if not os.path.exists(p):
            open(p, "a", encoding="utf-8").close()
    run_path = os.path.join(ledger_dir, FILES[0])
    obs_path = os.path.join(ledger_dir, FILES[1])
    ev_path = os.path.join(ledger_dir, FILES[2])
    have_runs = {r.get("run_id") for r in _read_file(run_path)}
    have_obs = {o.get("observation_id") for o in _read_file(obs_path)}
    with open(run_path, "a", encoding="utf-8") as fh:
        for r in runs:
            if r["run_id"] not in have_runs:
                have_runs.add(r["run_id"])
                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    with open(obs_path, "a", encoding="utf-8") as fh:
        for o in observations:
            if o["observation_id"] not in have_obs:
                have_obs.add(o["observation_id"])
                fh.write(json.dumps(o, ensure_ascii=False, sort_keys=True) + "\n")
    with open(ev_path, "a", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")


def read(ledger_dir):
    return Ledger(
        runs=_read_file(os.path.join(ledger_dir, FILES[0])),
        observations=_read_file(os.path.join(ledger_dir, FILES[1])),
        events=_read_file(os.path.join(ledger_dir, FILES[2])),
    )
'''


def _norm(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def _key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _norm(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _norm(fact["entity_name"]),
                 _norm(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _norm(fact["entity_name"]),
                 _norm(fact["relation"]), fact["target_type"], _norm(fact["target_name"])]
    return "|".join(parts)


def _fact(kind, name, source_id, start, end, attribute=None, value=None,
          relation=None, target_name=None):
    return {
        "kind": kind,
        "entity_type": "company",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": None if value is None else "string",
        "target_type": "company" if kind == "relationship" else None,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": source_id,
            "location": {"start": start, "end": end},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _obs(run, fact):
    oid = hashlib.sha256(
        (run + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"))).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": _key(fact),
        "fact": fact,
        "message_id": None,
    }


def _synthetic_data():
    sources = {"run-a": "doc.txt", "run-b": "doc.txt", "run-c": "other.txt"}
    long_name = "Acme Widget Company"
    short_name = "Acme Widget Co"  # tokens Jaccard 2/4 = 0.5: similar
    pairs = []

    def add(n, correct, earlier, later):
        pairs.append({"n": n, "correct": correct, "earlier": earlier, "later": later})

    # 1: equal claim keys -> 99
    add(1, True,
        _obs("run-a", _fact("entity", long_name, "doc.txt", 0, 10)),
        _obs("run-b", _fact("entity", "acme  widget COMPANY", "doc.txt", 40, 50)))
    # 2: different sources -> 0
    add(2, False,
        _obs("run-a", _fact("entity", long_name, "doc.txt", 0, 10)),
        _obs("run-c", _fact("entity", long_name, "other.txt", 0, 10)))
    # 3: similar entity names, no span overlap -> 1 + 1 (entity) = 2
    add(3, True,
        _obs("run-a", _fact("entity", long_name, "doc.txt", 0, 10)),
        _obs("run-b", _fact("entity", short_name, "doc.txt", 20, 30)))
    # 5: relationship, similar names and targets, same relation, overlap -> 3
    add(5, True,
        _obs("run-a", _fact("relationship", long_name, "doc.txt", 0, 10,
                            relation="supplies", target_name="Globex Trading Company")),
        _obs("run-b", _fact("relationship", short_name, "doc.txt", 5, 15,
                            relation="supplies", target_name="Globex Trading Co")))
    # 6: attribute, different slot, same value, overlap -> 1 + 1 + 0 + 1 = 3
    add(6, True,
        _obs("run-a", _fact("attribute", long_name, "doc.txt", 0, 10,
                            attribute="founded", value="1999")),
        _obs("run-b", _fact("attribute", short_name, "doc.txt", 5, 15,
                            attribute="established", value="1999")))
    # 16: attribute, neither slot nor value the same -> 0
    add(16, False,
        _obs("run-a", _fact("attribute", long_name, "doc.txt", 0, 10,
                            attribute="revenue", value="10")),
        _obs("run-b", _fact("attribute", short_name, "doc.txt", 0, 10,
                            attribute="headcount", value="20")))
    # 19: attribute, same slot, different value, no overlap -> 1 + 1 = 2
    add(19, True,
        _obs("run-a", _fact("attribute", long_name, "doc.txt", 0, 10,
                            attribute="revenue", value="10")),
        _obs("run-b", _fact("attribute", short_name, "doc.txt", 20, 30,
                            attribute="Revenue", value="12")))
    # 24: relationship whose target names are not similar -> 0
    add(24, False,
        _obs("run-a", _fact("relationship", long_name, "doc.txt", 0, 10,
                            relation="supplies", target_name="Globex Trading Company")),
        _obs("run-b", _fact("relationship", short_name, "doc.txt", 0, 10,
                            relation="supplies", target_name="Initech Software")))
    return {"pairs": pairs, "sources": sources}


# --------------------------------------------------------------------------
# Fixture
# --------------------------------------------------------------------------

@pytest.fixture
def dataset(monkeypatch, tmp_path):
    root = _real_repo_root()
    if root is not None:
        # score() reaches fact-ledger through dependency loading, whose
        # repo_root defaults to the current working directory.
        monkeypatch.chdir(root)
        with open(root.joinpath(*FIXTURE_PARTS), encoding="utf-8") as fh:
            return json.load(fh), True
    repo = tmp_path / "repo"
    dep = repo / "gen" / "fact-ledger"
    dep.mkdir(parents=True)
    (dep / "fact_ledger.py").write_text(FAKE_FACT_LEDGER, encoding="utf-8")
    monkeypatch.chdir(repo)
    return _synthetic_data(), False


def _scores(data):
    sources = data["sources"]
    result = {}
    for pair in data["pairs"]:
        result[pair["n"]] = claim_identity.score(pair["later"], pair["earlier"], sources)
    return result


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------

def test_min_score_is_two():
    assert claim_identity.MIN_SCORE == 2


def test_fixture_shape(dataset):
    data, real = dataset
    numbers = [pair["n"] for pair in data["pairs"]]
    assert len(set(numbers)) == len(numbers)
    for pair in data["pairs"]:
        for key in ("n", "correct", "earlier", "later"):
            assert key in pair
    for n in (2, 16, 19, 24):
        assert n in numbers, "pair " + repr(n) + " missing from fixture"
    if real:
        assert len(data["pairs"]) == 123


def test_every_correct_pair_scores_at_least_min_score(dataset):
    data, real = dataset
    scores = _scores(data)
    correct = [pair for pair in data["pairs"] if pair["correct"] is True]
    if real:
        assert len(correct) == 119
    failing = {
        pair["n"]: scores[pair["n"]]
        for pair in correct
        if scores[pair["n"]] < claim_identity.MIN_SCORE
    }
    assert failing == {}


def test_pairs_2_16_24_score_zero(dataset):
    data, _real = dataset
    scores = _scores(data)
    for n in (2, 16, 24):
        assert n in scores, "pair " + repr(n) + " missing from fixture"
        assert scores[n] == 0, "pair " + repr(n) + " scored " + repr(scores[n])


def test_pair_19_scores_two(dataset):
    data, _real = dataset
    scores = _scores(data)
    assert 19 in scores
    assert scores[19] == 2


def test_scores_are_ints(dataset):
    data, _real = dataset
    scores = _scores(data)
    for n, value in scores.items():
        assert isinstance(value, int) and not isinstance(value, bool), n