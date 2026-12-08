# hotdocs-criterion: sha256:147ac7febc1cc9c2ef03a5ea0ff796cf21f3368a88d41c09eb740343f3c259bf
import os
from pathlib import Path

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_disc_003_overlapping_paths_and_outside_file(tmp_path_factory):
    w = tmp_path_factory.mktemp("workspace").resolve()
    o = tmp_path_factory.mktemp("outside").resolve()

    # o must be outside w
    assert w not in o.parents and o != w

    (w / "factpull.toml").write_text("", encoding="utf-8")
    sources_dir = w / "sources"
    sources_dir.mkdir()
    a_csv = sources_dir / "a.csv"
    a_csv.write_bytes(b"id,name\n1,x\n")

    b_txt = o / "b.txt"
    b_txt.write_bytes(b"hello outside\n")

    result = source_discovery.discover(
        [str(sources_dir), str(a_csv), str(b_txt)],
        [],
        str(w),
    )

    result = list(result)
    assert len(result) == 2

    ids = [field(s, "source_id") for s in result]

    expected_outside_id = os.path.abspath(str(b_txt)).replace(os.sep, "/")

    assert ids.count("sources/a.csv") == 1
    assert ids.count(expected_outside_id) == 1
    assert sorted(ids) == sorted(["sources/a.csv", expected_outside_id])