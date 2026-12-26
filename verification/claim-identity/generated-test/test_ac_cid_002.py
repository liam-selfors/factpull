# hotdocs-criterion: sha256:9118be851d9f1323cbc817b8b05b45b0d7ad55c0daf726368c1c621dc240313a
import json
import os
from pathlib import Path

import pytest

import claim_identity


FIXTURE_REL = Path("examples") / "fixtures" / "claim-joins.json"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    roots = []
    module_file = Path(claim_identity.__file__).resolve()
    # Preferred: the parent of the gen directory holding claim_identity.py.
    for p in module_file.parents:
        if p.name == "gen":
            roots.append(p.parent)
    # Then the module's own directory and ancestors.
    roots.extend(module_file.parents)
    # Then this test file's ancestors (the test lives inside the repository).
    test_file = Path(__file__).resolve()
    roots.extend(test_file.parents)
    # Then the working directory and its ancestors.
    cwd = Path(os.getcwd()).resolve()
    roots.append(cwd)
    roots.extend(cwd.parents)
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _repo_root():
    for root in _candidate_roots():
        if (root / FIXTURE_REL).is_file():
            return root
    return None


@pytest.fixture
def fixture_data(monkeypatch):
    root = _repo_root()
    if root is None:
        pytest.skip(
            "fixture " + repr(str(FIXTURE_REL)) + " not found above "
            + repr(claim_identity.__file__) + " or this test file"
        )
    # score reaches fact-ledger's normalize through dependency loading with
    # the default repo_root ("."); only move to the repository root when the
    # current directory does not already provide the dependency and the
    # repository root does.
    cwd = Path(os.getcwd()).resolve()
    if not (cwd / "gen" / "fact-ledger").is_dir() and (root / "gen" / "fact-ledger").is_dir():
        monkeypatch.chdir(root)
    path = root / FIXTURE_REL
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return data


def test_ac_cid_002_hand_checked_pairs_score_as_specified(fixture_data):
    pairs = field(fixture_data, "pairs")
    sources = field(fixture_data, "sources")
    assert len(pairs) == 123

    scores = {}
    for pair in pairs:
        n = field(pair, "n")
        result = claim_identity.score(field(pair, "later"), field(pair, "earlier"), sources)
        assert isinstance(result, int)
        scores[n] = result

    correct = [pair for pair in pairs if field(pair, "correct") is True]
    assert len(correct) == 119

    assert claim_identity.MIN_SCORE == 2
    failing = [
        (field(pair, "n"), scores[field(pair, "n")])
        for pair in correct
        if scores[field(pair, "n")] < claim_identity.MIN_SCORE
    ]
    assert failing == [], "correct pairs scoring below MIN_SCORE: " + repr(failing)

    for n in (2, 16, 24):
        assert n in scores
        assert scores[n] == 0, "pair " + repr(n) + " scored " + repr(scores[n])
    assert 19 in scores
    assert scores[19] == 2, "pair 19 scored " + repr(scores[19])