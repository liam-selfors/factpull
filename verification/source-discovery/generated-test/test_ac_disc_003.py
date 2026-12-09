# hotdocs-criterion: sha256:389d5040cee3bd8dd5644403f8ca175f22dc66d211744eed69958a179ec4f33c
import hashlib
from pathlib import Path

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_disc_003_overlapping_paths_and_outside_file(tmp_path, tmp_path_factory):
    w = (tmp_path / "workspace").resolve()
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    a = sources_dir / "a.csv"
    a_bytes = b"id,name\n1,Acme\n"
    a.write_bytes(a_bytes)

    o = tmp_path_factory.mktemp("outside").resolve()
    assert w not in o.parents and o != w
    b = o / "b.txt"
    b_bytes = b"hello outside\n"
    b.write_bytes(b_bytes)

    result = source_discovery.discover(
        [str(sources_dir), str(a), str(b)],
        [],
        str(w),
    )

    result = list(result)
    assert len(result) == 2

    ids = [field(s, "source_id") for s in result]
    expected_outside_id = b.as_posix()

    assert ids.count("sources/a.csv") == 1
    assert ids.count(expected_outside_id) == 1
    assert sorted(ids) == ids
    assert set(ids) == {"sources/a.csv", expected_outside_id}

    by_id = {field(s, "source_id"): s for s in result}
    assert "\\" not in expected_outside_id
    assert field(by_id["sources/a.csv"], "content_hash") == hashlib.sha256(a_bytes).hexdigest()
    assert field(by_id[expected_outside_id], "content_hash") == hashlib.sha256(b_bytes).hexdigest()