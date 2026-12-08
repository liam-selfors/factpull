# hotdocs-criterion: sha256:207e560b2f7feecf7f9422829f2d83eef1dd6babdba0f52acb3a64b64f5849a7
import os

import pytest

import scan_task

INIT_USAGE = "factpull: usage: factpull init [DIR]\n"
SCAN_USAGE = "factpull: usage: factpull scan [--workspace DIR]\n"


def _cases(d):
    a = os.path.join(d, "a")
    b = os.path.join(d, "b")
    return [
        (["init", a, b], INIT_USAGE),
        (["init", "--force"], INIT_USAGE),
        (["scan", "--workspace"], SCAN_USAGE),
        (["scan", "extra"], SCAN_USAGE),
        (["scan", "--workspace", d, "extra"], SCAN_USAGE),
    ]


@pytest.mark.parametrize("index", range(5))
def test_usage_errors_return_3_and_touch_nothing(tmp_path, monkeypatch, capsys, index):
    d = tmp_path / "d"
    d.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    a = d / "a"
    b = d / "b"
    assert not a.exists()
    assert not b.exists()

    argv, expected_err = _cases(str(d))[index]
    capsys.readouterr()

    rc = scan_task.main(list(argv))
    out, err = capsys.readouterr()

    assert rc == 3
    assert out == ""
    assert err == expected_err
    assert not a.exists()
    assert not b.exists()
    # usage errors create nothing anywhere, including the current directory
    assert list(cwd.iterdir()) == []
    assert sorted(p.name for p in d.iterdir()) == []


def test_all_usage_errors_in_sequence(tmp_path, monkeypatch, capsys):
    d = tmp_path / "d"
    d.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    for argv, expected_err in _cases(str(d)):
        capsys.readouterr()
        rc = scan_task.main(list(argv))
        out, err = capsys.readouterr()
        assert rc == 3, argv
        assert out == "", argv
        assert err == expected_err, argv

    assert not (d / "a").exists()
    assert not (d / "b").exists()