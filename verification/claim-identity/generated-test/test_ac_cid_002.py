# hotdocs-criterion: sha256:a43b5f2f06b1f085fcef368ed61a940812c8df83ccb228c62ef32c67a84eb2d1
"""AC-CID-002: score() on the hand-checked claim-join pairs.

Given examples/fixtures/claim-joins.json (from the repository root, the
parent of the gen directory holding claim_identity.py), when
score(pair["later"], pair["earlier"], sources) is computed for every pair,
then every correct pair scores at least MIN_SCORE (119 pairs), pairs 2, 16
and 24 score 0, and pair 19 scores 2.
"""

import json
import os
from pathlib import Path

import pytest

import claim_identity


FIXTURE_PARTS = ("examples", "fixtures", "claim-joins.json")


def _candidate_roots():
    """Yield possible repository roots, the gen directory's parent first."""
    seen = []
    starts = [
        Path(claim_identity.__file__).resolve(),
        Path(__file__).resolve(),
        Path(os.getcwd()).resolve(),
    ]
    # First preference: the parent of a directory named "gen" above the module.
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p.parent not in seen:
                seen.append(p.parent)
    # Then any ancestor (or the start itself) of each start.
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p not in seen:
                seen.append(p)
    return seen


def _find_fixture():
    for root in _candidate_roots():
        path = root.joinpath(*FIXTURE_PARTS)
        if path.is_file():
            return root, path
    return None, None


@pytest.fixture
def scored(monkeypatch):
    root, path = _find_fixture()
    if path is None:
        pytest.skip(
            "examples/fixtures/claim-joins.json not found above "
            + repr(str(Path(claim_identity.__file__).resolve()))
        )
    # Dependencies resolve from repo_root (default: current working
    # directory) when <repo_root>/gen/<slug>/ exists, else from the tool root.
    if (root / "gen").is_dir():
        monkeypatch.chdir(root)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    pairs = data["pairs"]
    sources = data["sources"]
    results = {}
    for pair in pairs:
        results[pair["n"]] = claim_identity.score(
            pair["later"], pair["earlier"], sources
        )
    return pairs, results


def test_fixture_has_123_pairs(scored):
    pairs, results = scored
    assert len(pairs) == 123
    assert len(results) == 123


def test_every_correct_pair_scores_at_least_min_score(scored):
    pairs, results = scored
    correct = [pair for pair in pairs if pair["correct"] is True]
    assert len(correct) == 119
    failing = []
    for pair in correct:
        value = results[pair["n"]]
        if not (isinstance(value, int) and value >= claim_identity.MIN_SCORE):
            failing.append((pair["n"], value))
    assert failing == []


@pytest.mark.parametrize("number", [2, 16, 24])
def test_pairs_2_16_24_score_zero(scored, number):
    _, results = scored
    assert number in results
    assert results[number] == 0


def test_pair_19_scores_two(scored):
    _, results = scored
    assert 19 in results
    assert results[19] == 2