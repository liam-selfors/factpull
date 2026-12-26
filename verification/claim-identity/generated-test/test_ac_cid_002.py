# hotdocs-criterion: sha256:2b9abeddc4912e7f1d8e54211e5f175c9911d3c40ad1a87231763bce2e7745ea
"""AC-CID-002: score over the hand-checked claim-joins fixture.

Covers R-CID-001.
"""

import json
import os
import sys
from pathlib import Path

import pytest

import claim_identity


FIXTURE_REL = Path("examples") / "fixtures" / "claim-joins.json"


def _candidate_dirs():
    seen = []

    def add(p):
        try:
            p = Path(p)
        except TypeError:
            return
        if p not in seen:
            seen.append(p)

    starts = []
    for f in (claim_identity.__file__, __file__):
        if not f:
            continue
        starts.append(Path(os.path.abspath(f)))
        try:
            starts.append(Path(f).resolve())
        except OSError:
            pass
    # Preferred: the parent of the nearest directory named "gen".
    for module_file in starts:
        for p in module_file.parents:
            if p.name == "gen":
                add(p.parent)
                break
    # Fallbacks: any ancestor of the module file or of this test file.
    for module_file in starts:
        for p in module_file.parents:
            add(p)
    cwd = Path(os.getcwd())
    add(cwd)
    for p in cwd.parents:
        add(p)
    for entry in sys.path:
        if not entry:
            continue
        try:
            q = Path(os.path.abspath(entry))
        except (TypeError, ValueError):
            continue
        add(q)
        for p in q.parents:
            add(p)
    return seen


def _repo_root():
    for d in _candidate_dirs():
        try:
            if (d / FIXTURE_REL).is_file():
                return d
        except OSError:
            continue
    return None


def _load_fixture(root):
    with open(root / FIXTURE_REL, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture
def fixture_data(monkeypatch):
    root = _repo_root()
    if root is None:
        pytest.skip(
            "fixture " + str(FIXTURE_REL) + " not found above "
            + repr(claim_identity.__file__) + " or this test file"
        )
    # score may load its fact-ledger dependency relative to the current
    # working directory (repo_root defaults to "."); run from the repo root
    # when it holds a gen directory.
    if (root / "gen").is_dir():
        monkeypatch.chdir(root)
    return _load_fixture(root)


def _scores(data):
    sources = data["sources"]
    result = {}
    for pair in data["pairs"]:
        result[pair["n"]] = (
            pair,
            claim_identity.score(pair["later"], pair["earlier"], sources),
        )
    return result


def test_fixture_shape(fixture_data):
    pairs = fixture_data["pairs"]
    assert len(pairs) == 123
    assert sum(1 for p in pairs if p["correct"] is True) == 119
    assert isinstance(fixture_data["sources"], dict)


def test_every_correct_pair_scores_at_least_min_score(fixture_data):
    scored = _scores(fixture_data)
    correct = [(n, s) for n, (p, s) in scored.items() if p["correct"] is True]
    assert len(correct) == 119
    failing = [(n, s) for n, s in correct if not s >= claim_identity.MIN_SCORE]
    assert failing == []


def test_scores_are_integers(fixture_data):
    scored = _scores(fixture_data)
    for n, (_pair, s) in scored.items():
        assert isinstance(s, int) and not isinstance(s, bool), (n, s)


@pytest.mark.parametrize("number", [2, 16, 24])
def test_named_pairs_score_zero(fixture_data, number):
    scored = _scores(fixture_data)
    assert number in scored
    _pair, s = scored[number]
    assert s == 0


def test_pair_19_scores_two(fixture_data):
    scored = _scores(fixture_data)
    assert 19 in scored
    _pair, s = scored[19]
    assert s == 2


def test_min_score_value():
    assert claim_identity.MIN_SCORE == 2