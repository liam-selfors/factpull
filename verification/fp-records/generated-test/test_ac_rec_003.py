# hotdocs-criterion: sha256:7056223bfa0c6328adea5728dc51d0ac582f5ca7ede9456a6288431a0e4e6c87
import copy
import re

import fp_records


def _fact_dict(value, confidence):
    return {
        "kind": "attribute",
        "entity_type": "person",
        "entity_name": "Jane Doe",
        "attribute": "job_title",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "sources/memo.md",
            "location": {
                "row": None,
                "column": None,
                "pointer": None,
                "start": 10,
                "end": 25,
                "page": None,
            },
            "quote": "Jane Doe as CFO",
            "confidence": confidence,
        },
    }


def test_fact_id_ignores_confidence_and_depends_on_value():
    f1 = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CFO", 0.4)))
    f2 = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CFO", 0.9)))
    f3 = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CEO", 0.4)))

    id1 = fp_records.fact_id(f1)
    id2 = fp_records.fact_id(f2)
    id3 = fp_records.fact_id(f3)

    assert id1 == id2
    assert id3 != id1
    assert id3 != id2

    pattern = re.compile(r"[0-9a-f]{16}")
    for fid in (id1, id2, id3):
        assert isinstance(fid, str)
        assert pattern.fullmatch(fid), fid