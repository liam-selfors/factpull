# hotdocs-criterion: sha256:4ae33c1fe07d3aee27ae76aa4eaf6c67c04b87e8db1b58cc9bbe59b268701fb4
"""AC-CID-002: score on the hand-checked claim-join pairs (covers R-CID-001)."""

import json
import os
import sys
from pathlib import Path

import pytest

import claim_identity


FIXTURE_REL = Path("examples") / "fixtures" / "claim-joins.json"


def _candidate_roots(extra=()):
    seen = []

    def add(p):
        if not p:
            return
        try:
            p = Path(p).resolve()
        except (OSError, TypeError, ValueError):
            return
        if p not in seen:
            seen.append(p)

    def add_with_parents(p):
        if not p:
            return
        try:
            p = Path(p).resolve()
        except (OSError, TypeError, ValueError):
            return
        add(p)
        for q in p.parents:
            add(q)

    module_file = Path(claim_identity.__file__).resolve()
    # Preferred: the parent of the gen directory holding claim_identity.py.
    for p in module_file.parents:
        if p.name == "gen":
            add(p.parent)
    add_with_parents(module_file.parent)
    here = Path(__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            add(p.parent)
    add_with_parents(here.parent)
    for p in extra:
        add_with_parents(p)
    for name in ("REPO_ROOT", "FACTPULL_ROOT", "PYTEST_ROOTDIR"):
        add_with_parents(os.environ.get(name))
    add_with_parents(os.getcwd())
    for entry in sys.path:
        if entry:
            add_with_parents(entry)
    return seen


def _repo_root(extra=()):
    for root in _candidate_roots(extra):
        if (root / FIXTURE_REL).is_file():
            return root
    return None


def _dependency_root(fixture_root, extra=()):
    # score reaches fact-ledger's normalize through dependency loading, whose
    # repo_root defaults to the current working directory.
    candidates = [fixture_root] + _candidate_roots(extra)
    for root in candidates:
        if (root / "gen" / "fact-ledger").is_dir():
            return root
    return None


def _extra_roots(request):
    extra = []
    config = request.config
    for attr in ("rootpath", "rootdir", "invocation_dir"):
        value = getattr(config, attr, None)
        if value is not None:
            extra.append(str(value))
    params = getattr(config, "invocation_params", None)
    if params is not None and getattr(params, "dir", None) is not None:
        extra.append(str(params.dir))
    return extra


@pytest.fixture
def scored(monkeypatch, request):
    extra = _extra_roots(request)
    root = _repo_root(extra)
    if root is None:
        pytest.skip(
            "cannot find " + str(FIXTURE_REL) + " above "
            + repr(claim_identity.__file__)
        )
    dep_root = _dependency_root(root, extra)
    if dep_root is not None:
        monkeypatch.chdir(dep_root)
    with open(root / FIXTURE_REL, encoding="utf-8") as fh:
        data = json.load(fh)
    pairs = data["pairs"]
    sources = data["sources"]
    results = {}
    for pair in pairs:
        s = claim_identity.score(pair["later"], pair["earlier"], sources)
        results[pair["n"]] = (pair, s)
    return pairs, results


def test_fixture_shape(scored):
    pairs, results = scored
    assert len(pairs) == 123
    assert len(results) == 123


def test_correct_pairs_score_at_least_min_score(scored):
    pairs, results = scored
    correct = [p for p in pairs if p["correct"] is True]
    assert len(correct) == 119
    failures = []
    for pair in correct:
        s = results[pair["n"]][1]
        assert isinstance(s, int)
        if s < claim_identity.MIN_SCORE:
            failures.append((pair["n"], s))
    assert failures == [], (
        "correct pairs scoring below MIN_SCORE: " + repr(failures)
    )


def test_min_score_value():
    assert claim_identity.MIN_SCORE == 2


@pytest.mark.parametrize("n", [2, 16, 24])
def test_named_pairs_score_zero(scored, n):
    _, results = scored
    assert n in results
    assert results[n][1] == 0


def test_pair_19_scores_two(scored):
    _, results = scored
    assert 19 in results
    assert results[19][1] == 2