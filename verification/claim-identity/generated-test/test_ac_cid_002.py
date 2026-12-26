# hotdocs-criterion: sha256:85a6fa1e7e762c41bfc4eb6b6f996aacdcc668824bb9baf58b9764e7492ca86c
"""AC-CID-002: score over the hand-checked claim-joins fixture.

Given examples/fixtures/claim-joins.json (found beside the gen directory that
holds claim_identity.py, else in a directory above this test file), whose
"pairs" are 123 hand-checked pairs and whose "sources" maps run ids to source
ids, scoring every pair's later observation against its earlier one gives at
least MIN_SCORE for every correct pair (119 of them), 0 for pairs 2, 16 and
24, and 2 for pair 19.
"""

import json
import os
import sys
from pathlib import Path

import pytest

import claim_identity


FIXTURE = Path("examples") / "fixtures" / "claim-joins.json"


def _module_files():
    files = []
    for raw in (
        getattr(claim_identity, "__file__", None),
        getattr(getattr(claim_identity, "__spec__", None), "origin", None),
    ):
        if not raw:
            continue
        for p in (Path(raw), Path(os.path.abspath(raw))):
            if p not in files:
                files.append(p)
        try:
            r = Path(raw).resolve()
            if r not in files:
                files.append(r)
        except OSError:
            pass
    return files


def _with_parents(p):
    out = []
    try:
        p = Path(p)
        if not p.is_absolute():
            p = Path(os.path.abspath(str(p)))
    except (TypeError, ValueError, OSError):
        return out
    out.append(p)
    out.extend(p.parents)
    try:
        r = p.resolve()
        out.append(r)
        out.extend(r.parents)
    except OSError:
        pass
    return out


def _candidate_roots(request):
    roots = []

    def add(p):
        if p not in roots:
            roots.append(p)

    module_files = _module_files()
    # 1. The parent of the gen directory holding claim_identity.py.
    for module_file in module_files:
        for parent in module_file.parents:
            if parent.name == "gen":
                add(parent.parent)
                break
    # 2. Each directory above this test file.
    for test_file in (Path(__file__), Path(os.path.abspath(__file__))):
        for parent in test_file.parents:
            add(parent)
    try:
        for parent in Path(__file__).resolve().parents:
            add(parent)
    except OSError:
        pass
    # Fallbacks: other places the project root may be visible from.
    for module_file in module_files:
        for parent in module_file.parents:
            add(parent)
    extra = [os.getcwd()]
    try:
        extra.append(str(request.config.rootpath))
    except Exception:
        pass
    try:
        extra.append(str(request.config.invocation_params.dir))
    except Exception:
        pass
    extra.extend([sys.prefix, getattr(sys, "base_prefix", sys.prefix), os.path.dirname(sys.executable or "")])
    extra.extend(entry for entry in sys.path if entry)
    for value in os.environ.values():
        for piece in value.split(os.pathsep):
            if piece and os.path.isabs(piece):
                try:
                    if os.path.isdir(piece):
                        extra.append(piece)
                except (OSError, ValueError):
                    pass
    for e in extra:
        if not e:
            continue
        for p in _with_parents(e):
            add(p)
    return roots


def _fixture_path(request):
    roots = _candidate_roots(request)
    for root in roots:
        candidate = root / FIXTURE
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    pytest.fail("cannot find " + str(FIXTURE) + " in any of " + repr([str(r) for r in roots]))


@pytest.fixture(scope="module")
def data(request):
    with open(_fixture_path(request), encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(scope="module")
def scores(data):
    sources = data["sources"]
    result = {}
    for pair in data["pairs"]:
        result[pair["n"]] = claim_identity.score(pair["later"], pair["earlier"], sources)
    return result


def test_fixture_has_123_pairs(data):
    assert len(data["pairs"]) == 123


def test_every_correct_pair_scores_at_least_min_score(data, scores):
    correct = [pair for pair in data["pairs"] if pair["correct"] is True]
    assert len(correct) == 119
    failing = [
        (pair["n"], scores[pair["n"]])
        for pair in correct
        if not scores[pair["n"]] >= claim_identity.MIN_SCORE
    ]
    assert failing == [], "correct pairs scoring below MIN_SCORE: " + repr(failing)


def test_min_score_is_two():
    assert claim_identity.MIN_SCORE == 2


@pytest.mark.parametrize("n", [2, 16, 24])
def test_named_pairs_score_zero(scores, n):
    assert n in scores, "pair " + repr(n) + " is not in the fixture"
    assert scores[n] == 0


def test_pair_19_scores_two(scores):
    assert 19 in scores, "pair 19 is not in the fixture"
    assert scores[19] == 2