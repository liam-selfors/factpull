# hotdocs-criterion: sha256:edaa6edd018f4972ac3832fa6d40ca973278783b62adefab9e8d46987c5164ec
import json
from pathlib import Path

import pytest

import claim_identity


def record_line(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def make_ledger_dir(base, name):
    d = Path(base) / name
    d.mkdir(parents=True)
    lines = []
    for i, cid in enumerate(["g", "h", "k"]):
        lines.append(record_line({
            "observation_id": "obs" + str(i),
            "claim_id": cid,
            "claim_key": "entity|company|" + cid,
            "rule": "new",
            "matched": None,
        }))
    (d / "claims.jsonl").write_text("".join(lines), encoding="utf-8")
    return d


def group_path(d):
    return Path(d) / "groups.jsonl"


def read_groups(d):
    return group_path(d).read_text(encoding="utf-8")


def parse_lines(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def call(members, d, now):
    result = claim_identity.name_groups(members, str(d), now=now)
    return dict(result)


def test_ac_cid_006_main_sequence(tmp_path):
    d = make_ledger_dir(tmp_path, "main")

    # t1: no joins, no file.
    assert call([["g"], ["h"], ["k"]], d, "t1") == {"g": "g", "h": "h", "k": "k"}
    assert not group_path(d).exists()

    # t2: h joins g; the older ID names the joined claim.
    assert call([["h", "g"], ["k"]], d, "t2") == {"h": "g", "g": "g", "k": "k"}
    after_t2 = read_groups(d)
    assert parse_lines(after_t2) == [{"at": "t2", "claim_id": "h", "group": "g"}]
    assert after_t2 == record_line({"at": "t2", "claim_id": "h", "group": "g"})

    # t3: the join is undone.
    assert call([["g"], ["h"], ["k"]], d, "t3") == {"g": "g", "h": "h", "k": "k"}
    after_t3 = read_groups(d)
    assert after_t3.startswith(after_t2)
    added = after_t3[len(after_t2):]
    assert parse_lines(added) == [{"at": "t3", "claim_id": "h", "group": "h"}]
    assert added == record_line({"at": "t3", "claim_id": "h", "group": "h"})

    # t6: unregistered ID.
    with pytest.raises(claim_identity.RegistryError) as excinfo:
        call([["x"]], d, "t6")
    assert str(excinfo.value).endswith("claim x is not registered")
    assert read_groups(d) == after_t3

    # t8: an ID in two groups, nothing written.
    with pytest.raises(ValueError) as excinfo:
        call([["g", "h"], ["h"]], d, "t8")
    assert str(excinfo.value) == "claim h is in two groups"
    assert read_groups(d) == after_t3


def test_ac_cid_006_name_kept_when_id_not_observed(tmp_path):
    d = make_ledger_dir(tmp_path, "unobserved")
    content = record_line({"at": "t2", "claim_id": "h", "group": "g"})
    group_path(d).write_text(content, encoding="utf-8")

    assert call([["h"], ["k"]], d, "t4") == {"h": "g", "k": "k"}
    assert read_groups(d) == content


def test_ac_cid_006_part_keeps_older_name(tmp_path):
    d = make_ledger_dir(tmp_path, "parted")
    content = (
        record_line({"at": "t2", "claim_id": "h", "group": "g"})
        + record_line({"at": "t2", "claim_id": "k", "group": "g"})
    )
    group_path(d).write_text(content, encoding="utf-8")

    assert call([["k"], ["h"]], d, "t5") == {"h": "g", "k": "k"}
    after = read_groups(d)
    assert after.startswith(content)
    added = after[len(content):]
    assert parse_lines(added) == [{"at": "t5", "claim_id": "k", "group": "k"}]
    assert added == record_line({"at": "t5", "claim_id": "k", "group": "k"})


def test_ac_cid_006_cut_off_last_line_removed(tmp_path, capsys):
    d = make_ledger_dir(tmp_path, "cutoff")
    group_path(d).write_text('{"at": "t2", "claim', encoding="utf-8")
    capsys.readouterr()

    assert call([["g"], ["h"], ["k"]], d, "t7") == {"g": "g", "h": "h", "k": "k"}
    if group_path(d).exists():
        assert read_groups(d) == ""
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    with pytest.raises(ValueError) as excinfo:
        call([["g", "h"], ["h"]], d, "t8")
    assert str(excinfo.value) == "claim h is in two groups"
    if group_path(d).exists():
        assert read_groups(d) == ""