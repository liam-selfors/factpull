# hotdocs-criterion: sha256:dfb1d02b898ccb01cb75ae353cbc0fb29cb00439c50fbaa59d40b345caa26335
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
                "start": 16,
                "end": 31,
                "page": None,
            },
            "quote": "Jane Doe as CFO",
            "confidence": confidence,
        },
    }


HEX16 = re.compile(r"^[0-9a-f]{16}$")


def test_fact_id_ignores_confidence_and_depends_on_value():
    f_low = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CFO", 0.4)))
    f_high = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CFO", 0.9)))
    f_ceo = fp_records.fact_from_dict(copy.deepcopy(_fact_dict("CEO", 0.4)))

    id_low = fp_records.fact_id(f_low)
    id_high = fp_records.fact_id(f_high)
    id_ceo = fp_records.fact_id(f_ceo)

    for value in (id_low, id_high, id_ceo):
        assert isinstance(value, str)
        assert HEX16.match(value), value

    assert id_low == id_high
    assert id_ceo != id_low
    assert id_ceo != id_high