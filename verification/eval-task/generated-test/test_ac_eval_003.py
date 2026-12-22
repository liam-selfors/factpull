# hotdocs-criterion: sha256:3fa2122441904b117f4132a18af8f984260f37105285648dd1dcca671b22df7f
import duckdb
import pytest

import eval_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def keys_of(value):
    if isinstance(value, dict):
        return list(value.keys())
    return list(vars(value).keys())


CLAIMS = [
    ("k1", "decision", "Case", "material", None, "plastic"),
    ("k2", "decision", "Case thickness", "value", None, "2.5 cm"),
    ("k3", "decision", "Battery", "power", None, "battery only"),
    ("k4", "decision", "Regular chip", "supersedes", "Advanced chip", "true"),
    ("k5", "risk", "Yellow", None, None, "true"),
]

DISCREPANCIES = [
    ("d1", "cross_source", "k1",
     "ami-design-spec row 1: material = Rubber / decision \"Case\": material = plastic",
     "sources/a.vtt, sources/spec.csv"),
    ("d2", "value_conflict", "k2", "2 cm / 2.5 cm", "sources/a.vtt, sources/r.docx"),
    ("d3", "value_conflict", "k3", "battery / battery only", "sources/a.vtt"),
    ("d4", "superseded", "k4", "true", "sources/a.vtt"),
    ("d5", "unstable", "k5", "true", "sources/a.vtt"),
    ("d6", "contradiction", "k1", "x / y", "sources/a.vtt"),
]

KEY = {
    "expected": [
        {"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]],
         "sources": ["sources/spec.csv"]},
        {"id": "x2", "cases": ["c"], "kinds": ["value_conflict", "contradiction"], "all": [["thick"]]},
        {"id": "x3", "cases": ["c"], "kinds": ["superseded"], "all": [["chip"]]},
        {"id": "x4", "cases": ["c"], "kinds": ["superseded"], "all": [["lcd"]]},
        {"id": "x5", "cases": ["other"], "kinds": ["cross_source"], "all": [[""]]},
    ],
    "false_alarms": [
        {"id": "f1", "kinds": ["value_conflict"], "all": [["battery only"]]},
        {"id": "f2", "cases": ["other"], "kinds": [], "all": [], "ids": ["d6"]},
    ],
}


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "eval.duckdb")
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR)"
        )
        for row in CLAIMS:
            con.execute("INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?)", list(row))
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR)"
        )
        for row in DISCREPANCIES:
            con.execute("INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?)", list(row))
    finally:
        con.close()
    return path


def as_plain(value):
    if isinstance(value, dict):
        return {k: as_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [as_plain(v) for v in value]
    return value


def test_score_disagreements_with_key_for_case_c(db):
    result = eval_task.score_disagreements(db, KEY, "c")

    assert keys_of(result) == [
        "expected", "found", "recall", "missing", "totals", "by_kind", "flags", "other",
    ]
    assert field(result, "expected") == 4
    assert field(result, "found") == 3
    assert field(result, "recall") == pytest.approx(0.75)
    assert list(field(result, "missing")) == ["x4"]

    totals = field(result, "totals")
    assert keys_of(totals) == ["flags", "real", "noise", "unlabelled", "precision", "precision_floor"]
    assert field(totals, "flags") == 5
    assert field(totals, "real") == 3
    assert field(totals, "noise") == 1
    assert field(totals, "unlabelled") == 1
    assert field(totals, "precision") == pytest.approx(0.75)
    assert field(totals, "precision_floor") == pytest.approx(0.6)

    by_kind = field(result, "by_kind")
    assert keys_of(by_kind) == [
        "value_conflict", "superseded", "contradiction", "cross_source", "dropped",
    ]
    expected_by_kind = {
        "value_conflict": {"flags": 2, "real": 1, "noise": 1, "unlabelled": 0,
                           "precision": 0.5, "precision_floor": 0.5},
        "superseded": {"flags": 1, "real": 1, "noise": 0, "unlabelled": 0,
                       "precision": 1.0, "precision_floor": 1.0},
        "contradiction": {"flags": 1, "real": 0, "noise": 0, "unlabelled": 1,
                          "precision": None, "precision_floor": 0.0},
        "cross_source": {"flags": 1, "real": 1, "noise": 0, "unlabelled": 0,
                         "precision": 1.0, "precision_floor": 1.0},
        "dropped": {"flags": 0, "real": 0, "noise": 0, "unlabelled": 0,
                    "precision": None, "precision_floor": None},
    }
    for kind, want in expected_by_kind.items():
        entry = field(by_kind, kind)
        for name, value in want.items():
            got = field(entry, name)
            if value is None:
                assert got is None, (kind, name, got)
            else:
                assert got == pytest.approx(value), (kind, name, got)

    flags = list(field(result, "flags"))
    assert [field(f, "discrepancy_id") for f in flags] == ["d2", "d3", "d4", "d6", "d1"]
    assert [field(f, "label") for f in flags] == ["real", "noise", "real", "unlabelled", "real"]

    first = flags[0]
    assert keys_of(first) == ["discrepancy_id", "kind", "label", "matches", "text", "sources"]
    assert field(first, "discrepancy_id") == "d2"
    assert field(first, "kind") == "value_conflict"
    assert field(first, "label") == "real"
    assert list(field(first, "matches")) == ["x2"]
    assert field(first, "text") == "decision | case thickness | value | 2.5 cm | 2 cm / 2.5 cm"
    assert list(field(first, "sources")) == ["sources/a.vtt", "sources/r.docx"]

    assert as_plain(field(result, "other")) == {"unstable": 1}


def test_score_disagreements_without_key(db):
    result = eval_task.score_disagreements(db, None, "c")

    assert field(result, "expected") == 0
    assert field(result, "recall") is None
    assert list(field(result, "missing")) == []
    flags = list(field(result, "flags"))
    assert flags
    for flag in flags:
        assert field(flag, "label") == "unlabelled"
        assert list(field(flag, "matches")) == []


def test_score_disagreements_with_key_for_other_case(db):
    result = eval_task.score_disagreements(db, KEY, "other")

    assert field(result, "expected") == 1
    assert field(result, "found") == 1
    flags = list(field(result, "flags"))
    d6 = [f for f in flags if field(f, "discrepancy_id") == "d6"]
    assert len(d6) == 1
    assert field(d6[0], "label") == "noise"