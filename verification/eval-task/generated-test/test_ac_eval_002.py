# hotdocs-criterion: sha256:c25298ec23ff1757a210a1f30dd2bc2de419bd0c2705ad2c00f8f9de283bae06
import duckdb

import eval_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_db(path):
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "CREATE TABLE main.entity (entity_key BIGINT, entity_type VARCHAR, "
            "name VARCHAR, participant_id VARCHAR)"
        )
        con.executemany(
            "INSERT INTO main.entity VALUES (?, ?, ?, ?)",
            [
                (1, "decision", "Plastic case", None),
                (2, "decision", "Advanced chip", None),
                (3, "decision", "Regular chip", None),
                (4, "person", "Bob", None),
                (5, "decision", "Rating of 5", None),
            ],
        )
        con.execute(
            "CREATE TABLE main.fact (entity_type VARCHAR, entity_name VARCHAR, "
            "kind VARCHAR, attribute VARCHAR, value VARCHAR, source_id VARCHAR)"
        )
        rows = [
            ("decision", "plastic case", "entity", None, None, "sources/a.vtt"),
            ("decision", "Plastic case", "attribute", "material", "plastic", "sources/a.vtt"),
            ("decision", "Regular chip", "entity", None, None, "sources/a.vtt"),
            ("decision", "Regular chip", "relationship", None, None, "sources/a.vtt"),
            ("decision", "Advanced chip", "entity", None, None, "sources/a.vtt"),
            ("person", "Bob", "entity", None, None, "sources/b.mbox"),
            ("decision", "Rating of 5", "entity", None, None, "sources/a.vtt"),
        ]
        for row in rows:
            con.execute("INSERT INTO main.fact VALUES (?, ?, ?, ?, ?, ?)", list(row))
        con.execute(
            "CREATE TABLE main.entity_link (from_entity_key BIGINT, relation VARCHAR, "
            "to_entity_key BIGINT)"
        )
        con.execute("INSERT INTO main.entity_link VALUES (3, 'supersedes', 2)")
    finally:
        con.close()


def make_key():
    return {
        "expected": [
            {"id": "e1", "source": "sources/a.vtt", "types": ["decision"],
             "all": [["plastic"], ["material"]]},
            {"id": "e2", "source": "sources/a.vtt", "types": ["decision"],
             "all": [["regular"]],
             "link": {"relation": "supersedes", "all": [["ADVANCED"]]}},
            {"id": "e3", "source": "sources/a.vtt", "types": ["decision"],
             "all": [["rubber"]]},
            {"id": "e4", "source": "sources/c.pdf", "types": ["*"], "all": [["x"]]},
            {"id": "e5", "types": ["person"], "all": [["bob"]]},
        ],
        "noise": [
            {"id": "n1", "types": ["decision"], "any": ["rating"]},
            {"id": "n2", "types": ["person"], "any": [""], "single_word": True},
            {"id": "n3", "types": ["decision"], "any": ["cas"]},
        ],
        "complete": [
            {"source": "sources/a.vtt", "types": ["decision"]},
            {"source": "sources/c.pdf", "types": ["*"]},
        ],
    }


def test_score_extraction_full(tmp_path):
    db = tmp_path / "db.duckdb"
    make_db(db)
    result = eval_task.score_extraction(
        str(db), [make_key()], ["sources/a.vtt", "sources/b.mbox"]
    )
    expected = {
        "expected": 4,
        "found": 3,
        "recall": 0.75,
        "missing": ["e3"],
        "found_ids": ["e1", "e2", "e5"],
        "noise": 2,
        "noise_by_item": {"n1": 1, "n2": 1, "n3": 0},
        "facts": 7,
        "entities": 5,
        "precision_entities": 4,
        "precision_matched": 2,
        "precision": 0.5,
    }
    assert isinstance(result, dict)
    assert result == expected
    assert list(result.keys()) == list(expected.keys())
    assert list(result["noise_by_item"].keys()) == ["n1", "n2", "n3"]


def test_score_extraction_empty_key(tmp_path):
    db = tmp_path / "db.duckdb"
    make_db(db)
    result = eval_task.score_extraction(
        str(db), [{"expected": [], "noise": []}], ["sources/a.vtt"]
    )
    assert field(result, "expected") == 0
    assert field(result, "recall") is None
    assert field(result, "missing") == []
    assert field(result, "found_ids") == []
    assert field(result, "noise") == 0
    assert field(result, "precision") is None


def test_score_extraction_missing_tables(tmp_path):
    empty = tmp_path / "empty.duckdb"
    con = duckdb.connect(str(empty))
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    result = eval_task.score_extraction(str(empty), [make_key()], ["sources/a.vtt"])
    assert field(result, "found") == 0
    assert field(result, "facts") == 0
    assert field(result, "entities") == 0
    assert field(result, "precision") is None