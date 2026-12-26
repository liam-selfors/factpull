# hotdocs-criterion: sha256:6f827bae03fccead5f2c5f9c27f9bcac63b63f73d8a14bc405a7f4919a76d9b7
import json
import os

import pytest

import claim_identity


def _record_line(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def _make_ledger_dir(tmp_path, name="ledger"):
    d = tmp_path / name
    d.mkdir()
    lines = []
    for i, cid in enumerate(["g", "h", "k"]):
        lines.append(_record_line({
            "observation_id": "obs" + str(i),
            "claim_id": cid,
            "claim_key": "entity|company|" + cid,
            "rule": "new",
            "matched": None,
        }))
    (d / "claims.jsonl").write_text("".join(lines), encoding="utf-8")
    return d


def _groups_path(d):
    return d / "groups.jsonl"


def _read_group_records(d):
    text = _groups_path(d).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _write_groups(d, records):
    _groups_path(d).write_text(
        "".join(_record_line(r) for r in records), encoding="utf-8"
    )


def test_join_and_undo_sequence(tmp_path):
    d = _make_ledger_dir(tmp_path)
    ds = str(d)

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], ds, now="t1")
    assert result == {"g": "g", "h": "h", "k": "k"}
    assert not _groups_path(d).exists()

    result = claim_identity.name_groups([["h", "g"], ["k"]], ds, now="t2")
    assert result == {"h": "g", "g": "g", "k": "k"}
    assert _read_group_records(d) == [{"at": "t2", "claim_id": "h", "group": "g"}]
    text = _groups_path(d).read_text(encoding="utf-8")
    assert len(text.splitlines()) == 1

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], ds, now="t3")
    assert result == {"g": "g", "h": "h", "k": "k"}
    assert _read_group_records(d) == [
        {"at": "t2", "claim_id": "h", "group": "g"},
        {"at": "t3", "claim_id": "h", "group": "h"},
    ]


def test_name_kept_when_its_id_no_longer_observed(tmp_path):
    d = _make_ledger_dir(tmp_path)
    _write_groups(d, [{"at": "t2", "claim_id": "h", "group": "g"}])
    before = _groups_path(d).read_bytes()

    result = claim_identity.name_groups([["h"], ["k"]], str(d), now="t4")
    assert result == {"h": "g", "k": "k"}
    assert _groups_path(d).read_bytes() == before


def test_part_older_keeps_name_other_takes_own(tmp_path):
    d = _make_ledger_dir(tmp_path)
    _write_groups(d, [
        {"at": "t2", "claim_id": "h", "group": "g"},
        {"at": "t2", "claim_id": "k", "group": "g"},
    ])
    before = _read_group_records(d)

    result = claim_identity.name_groups([["k"], ["h"]], str(d), now="t5")
    assert result == {"h": "g", "k": "k"}
    assert _read_group_records(d) == before + [
        {"at": "t5", "claim_id": "k", "group": "k"}
    ]


def test_unregistered_id_raises(tmp_path):
    d = _make_ledger_dir(tmp_path)
    with pytest.raises(claim_identity.RegistryError) as excinfo:
        claim_identity.name_groups([["x"]], str(d), now="t6")
    assert str(excinfo.value).endswith("claim x is not registered")


def test_cut_off_last_line_removed(tmp_path, capsys):
    d = _make_ledger_dir(tmp_path)
    _groups_path(d).write_text('{"at": "t2", "claim', encoding="utf-8")
    capsys.readouterr()

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t7")
    assert result == {"g": "g", "h": "h", "k": "k"}
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    if _groups_path(d).exists():
        assert _groups_path(d).read_text(encoding="utf-8") == ""


def test_id_in_two_groups_raises_and_writes_nothing(tmp_path):
    d = _make_ledger_dir(tmp_path)
    _write_groups(d, [{"at": "t2", "claim_id": "h", "group": "g"}])
    before = _groups_path(d).read_bytes()

    with pytest.raises(ValueError) as excinfo:
        claim_identity.name_groups([["g", "h"], ["h"]], str(d), now="t8")
    assert str(excinfo.value) == "claim h is in two groups"
    assert _groups_path(d).read_bytes() == before