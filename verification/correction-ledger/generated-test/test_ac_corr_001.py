# hotdocs-criterion: sha256:ecaf7aa52aca49d14ee21aa841e22e7b68c8659c7e1e3553560ac0380e0095a6
import hashlib
import json
import os
import re

import pytest

import correction_ledger


T = {
    "kind": "statement",
    "source_id": "b.eml",
    "claim_id": "c1",
    "message_id": "m2",
    "stated_value": "10000",
    "quote": "The Alder contract is 10,000.",
}

R1 = {
    "correction_id": "x1",
    "at": "2026-12-26T10:00:00Z",
    "action": "corrected",
    "actor": "person:liam",
    "note": "per invoice",
    "verb": "source_wrong",
    "target": T,
    "value": "1000",
}


def _ledger_file(d):
    return os.path.join(str(d), "corrections.jsonl")


def _names_line(message, n):
    return re.search(r"(?<!\d)" + str(n) + r"(?!\d)", message) is not None


def test_correction_id_formula():
    payload = "correction|" + json.dumps(
        [T, "source_wrong", "1000", "person:liam"], sort_keys=True, ensure_ascii=False
    )
    expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    got = correction_ledger.correction_id(T, "source_wrong", "1000", "person:liam")
    assert got == expected
    assert re.fullmatch(r"[0-9a-f]{16}", got)


def test_correction_id_differs_by_actor():
    a = correction_ledger.correction_id(T, "source_wrong", "1000", "person:liam")
    b = correction_ledger.correction_id(T, "source_wrong", "1000", "person:ann")
    assert a != b


def test_correction_id_ignores_key_order():
    t2 = dict(reversed(list(T.items())))
    assert list(t2.keys()) == list(reversed(list(T.keys())))
    assert t2 == T
    a = correction_ledger.correction_id(T, "source_wrong", "1000", "person:liam")
    b = correction_ledger.correction_id(t2, "source_wrong", "1000", "person:liam")
    assert a == b


def test_read_append_and_in_force(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    assert correction_ledger.read(str(d)) == []
    assert not os.path.exists(_ledger_file(d))

    correction_ledger.append(str(d), [dict(R1)])
    with open(_ledger_file(d), "r", encoding="utf-8", newline="") as f:
        text = f.read()
    assert text == json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n"
    assert correction_ledger.read(str(d)) == [R1]

    w1 = dict(R1)
    w1["action"] = "withdrawn"
    w1["at"] = "2026-12-26T11:00:00Z"
    correction_ledger.append(str(d), [w1])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == []

    r2 = dict(R1)
    r2["at"] = "2026-12-26T12:00:00Z"
    correction_ledger.append(str(d), [r2])
    records = correction_ledger.read(str(d))
    assert records == [R1, w1, r2]
    assert correction_ledger.in_force(records) == [r2]


def test_read_rejects_non_object_line(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    with open(_ledger_file(d), "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n")
        f.write("[1, 2]\n")
    with pytest.raises(correction_ledger.CorrectionError) as exc:
        correction_ledger.read(str(d))
    message = str(exc.value)
    assert "corrections.jsonl" in message
    assert _names_line(message, 2)


def test_read_rejects_object_missing_fields(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    with open(_ledger_file(d), "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n")
        f.write('{"correction_id": "x9"}\n')
    with pytest.raises(correction_ledger.CorrectionError) as exc:
        correction_ledger.read(str(d))
    assert _names_line(str(exc.value), 2)


def test_append_keeps_non_ascii_as_is(tmp_path):
    e = tmp_path / "e"
    e.mkdir()
    r3 = dict(R1)
    target = dict(T)
    target["quote"] = "Caf\u00e9 Alder is 10,000."
    r3["target"] = target
    correction_ledger.append(str(e), [r3])
    with open(_ledger_file(e), "r", encoding="utf-8", newline="") as f:
        text = f.read()
    assert "Caf\u00e9" in text
    assert "\\u00e9" not in text