# hotdocs-criterion: sha256:e0340817b5028c00a656caa8752f84138b830ec24597a7b2ed047bd33ba24856
import json
from pathlib import Path

import pytest

import claim_identity


def write_claims(d):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    lines = []
    for cid in ("g", "h", "k"):
        record = {
            "observation_id": "obs-" + cid,
            "claim_id": cid,
            "claim_key": "entity|company|" + cid,
            "rule": "new",
            "matched": None,
        }
        lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    (d / claim_identity.FILE).write_text("".join(lines), encoding="utf-8")


def group_line(at, claim_id, group):
    return json.dumps(
        {"at": at, "claim_id": claim_id, "group": group},
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"


def read_groups(d):
    path = Path(d) / claim_identity.GROUP_FILE
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_join_and_undo_sequence(tmp_path):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t1")
    assert result == {"g": "g", "h": "h", "k": "k"}
    assert not gpath.exists()

    result = claim_identity.name_groups([["h", "g"], ["k"]], str(d), now="t2")
    assert result == {"h": "g", "g": "g", "k": "k"}
    assert read_groups(d) == [{"at": "t2", "claim_id": "h", "group": "g"}]
    assert gpath.read_text(encoding="utf-8").count("\n") == 1

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t3")
    assert result == {"g": "g", "h": "h", "k": "k"}
    assert read_groups(d) == [
        {"at": "t2", "claim_id": "h", "group": "g"},
        {"at": "t3", "claim_id": "h", "group": "h"},
    ]


def test_name_kept_when_its_id_is_no_longer_observed(tmp_path):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE
    gpath.write_text(group_line("t2", "h", "g"), encoding="utf-8")
    before = gpath.read_bytes()

    result = claim_identity.name_groups([["h"], ["k"]], str(d), now="t4")
    assert result == {"h": "g", "k": "k"}
    assert gpath.read_bytes() == before


def test_part_keeps_older_name_and_unregistered_id_raises(tmp_path):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE
    gpath.write_text(
        group_line("t2", "h", "g") + group_line("t2", "k", "g"), encoding="utf-8"
    )

    result = claim_identity.name_groups([["k"], ["h"]], str(d), now="t5")
    assert result == {"h": "g", "k": "k"}
    assert read_groups(d) == [
        {"at": "t2", "claim_id": "h", "group": "g"},
        {"at": "t2", "claim_id": "k", "group": "g"},
        {"at": "t5", "claim_id": "k", "group": "k"},
    ]

    before = gpath.read_bytes()
    with pytest.raises(claim_identity.RegistryError) as excinfo:
        claim_identity.name_groups([["x"]], str(d), now="t6")
    assert str(excinfo.value).endswith("claim x is not registered")
    assert gpath.read_bytes() == before


def test_cut_off_last_line_is_removed_silently(tmp_path, capsys):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE
    gpath.write_text('{"at": "t2", "claim', encoding="utf-8")
    capsys.readouterr()

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t7")
    assert result == {"g": "g", "h": "h", "k": "k"}
    if gpath.exists():
        assert gpath.read_text(encoding="utf-8") == ""
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_id_in_two_groups_raises_before_writing(tmp_path):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE
    gpath.write_text(group_line("t2", "h", "g"), encoding="utf-8")
    before = gpath.read_bytes()

    with pytest.raises(ValueError) as excinfo:
        claim_identity.name_groups([["g", "h"], ["h"]], str(d), now="t8")
    assert str(excinfo.value) == "claim h is in two groups"
    assert gpath.read_bytes() == before


def test_id_in_two_groups_with_no_group_file_creates_none(tmp_path):
    d = tmp_path / "ledger"
    write_claims(d)
    gpath = d / claim_identity.GROUP_FILE

    with pytest.raises(ValueError) as excinfo:
        claim_identity.name_groups([["g", "h"], ["h"]], str(d), now="t8")
    assert str(excinfo.value) == "claim h is in two groups"
    assert not gpath.exists()