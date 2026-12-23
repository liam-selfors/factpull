# hotdocs-criterion: sha256:cdb2eba78cd96338eee6fdc3c60542a204a63fca23fd3a112d152f1614a95a4e
"""AC-CID-002: score() against the hand-checked claim-join fixture.

Covers: R-CID-001
"""

import json
import os
from pathlib import Path

import pytest

import claim_identity


FIXTURE_REL = Path("examples") / "fixtures" / "claim-joins.json"


def _search_up(start):
    """Return the fixture in the nearest directory at or above start that holds it."""
    try:
        start = Path(start).resolve()
    except OSError:
        return None
    for directory in [start] + list(start.parents):
        candidate = directory / FIXTURE_REL
        if candidate.is_file():
            return candidate
    return None


def find_fixture():
    """Find the fixture in the nearest directory above this test file that holds it.

    The test file is searched first (the repository root above it). When the
    test file has been copied somewhere without the fixture above it, the
    current working directory and its parents are tried next, and the
    component module's location only as a last resort.
    """
    here = Path(__file__).resolve()
    starts = [here.parent, Path(os.getcwd())]
    module_file = getattr(claim_identity, "__file__", None)
    if module_file:
        starts.append(Path(module_file).resolve().parent)
    for start in starts:
        found = _search_up(start)
        if found is not None:
            return found
    return None


@pytest.fixture(scope="module")
def fixture_data():
    path = find_fixture()
    if path is None:
        pytest.skip(
            "could not find " + str(FIXTURE_REL) + " above " + str(Path(__file__).resolve())
            + " or the working directory"
        )
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    assert isinstance(data, dict), "fixture must be a JSON object"
    assert "pairs" in data and "sources" in data
    return data


@pytest.fixture(scope="module")
def scores(fixture_data):
    sources = fixture_data["sources"]
    result = {}
    for pair in fixture_data["pairs"]:
        result[pair["n"]] = claim_identity.score(pair["later"], pair["earlier"], sources)
    return result


def test_fixture_has_123_pairs(fixture_data):
    assert len(fixture_data["pairs"]) == 123


def test_every_correct_pair_scores_at_least_min_score(fixture_data, scores):
    correct = [pair for pair in fixture_data["pairs"] if pair["correct"] is True]
    assert len(correct) == 119

    failing = []
    for pair in correct:
        value = scores[pair["n"]]
        assert isinstance(value, int) and not isinstance(value, bool)
        if value < claim_identity.MIN_SCORE:
            failing.append((pair["n"], value))
    assert failing == [], (
        "correct pairs scoring below MIN_SCORE (n, score): " + repr(failing)
    )


@pytest.mark.parametrize("n", [2, 16, 24])
def test_named_pairs_score_zero(scores, n):
    assert n in scores, "pair " + repr(n) + " missing from fixture"
    assert scores[n] == 0


def test_pair_19_scores_two(scores):
    assert 19 in scores, "pair 19 missing from fixture"
    assert scores[19] == 2