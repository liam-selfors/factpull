# hotdocs-criterion: sha256:03145b2793a6a112d2687077fec053c9b1810a80423137fce8c306a2b5523458
import os

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _slash(p):
    return str(p).replace(os.sep, "/").replace("\\", "/")


def test_ac_disc_003_overlapping_paths_and_outside_file(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    a = w / "sources" / "a.csv"
    a.write_bytes(b"id,name\n1,x\n")

    o = tmp_path / "o"
    o.mkdir()
    b = o / "b.txt"
    b.write_bytes(b"hello outside\n")

    result = source_discovery.discover(
        [str(w / "sources"), str(a), str(b)],
        [],
        str(w),
    )

    ids = [field(s, "source_id") for s in result]
    assert len(result) == 2, ids

    assert ids.count("sources/a.csv") == 1, ids

    acceptable_b_ids = {
        _slash(os.path.abspath(str(b))),
        _slash(os.path.realpath(str(b))),
    }
    others = [i for i in ids if i != "sources/a.csv"]
    assert len(others) == 1, ids
    assert others[0] in acceptable_b_ids, (others[0], acceptable_b_ids)