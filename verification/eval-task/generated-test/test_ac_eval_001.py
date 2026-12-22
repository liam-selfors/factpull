# hotdocs-criterion: sha256:07fba53d6e07cdea74efd43e75d9fc0019b22008e35eb532c50f47bdcc9a2df8
import json
import os

import pytest

import eval_task


USAGE = "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] [--case ID] [--cache DIR]\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    t = tmp_path
    (t / "cases.json").write_text(
        json.dumps({"cases": [{"id": "c", "sources": ["a.vtt"], "extraction_keys": ["ek.json"]}]}),
        encoding="utf-8",
    )
    (t / "a.vtt").write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello\n", encoding="utf-8")
    (t / "ek.json").write_text(json.dumps({"expected": [], "noise": []}), encoding="utf-8")
    monkeypatch.chdir(t)
    calls = []

    def build(workspace):
        calls.append(workspace)
        return 0

    return t, build, calls


@pytest.mark.parametrize(
    "argv",
    [
        ["eval", "--runs"],
        ["eval", "--runs", "0"],
        ["eval", "--runs", "21"],
        ["eval", "--runs", "x"],
        ["eval", "--out", "a", "--out", "b"],
        ["eval", "extra"],
        ["eval", "--bogus"],
    ],
)
def test_usage_errors(setup, capsys, argv):
    t, build, calls = setup
    capsys.readouterr()
    rc = eval_task.main(list(argv), build=build)
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == USAGE
    assert calls == []


def _run(argv, build, capsys):
    capsys.readouterr()
    rc = eval_task.main(argv, build=build)
    out, err = capsys.readouterr()
    return rc, out, err


def test_missing_cases_file(setup, capsys):
    t, build, calls = setup
    rc, out, err = _run(["eval", "--cases", "missing.json"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: cannot read cases file missing.json\n"
    assert calls == []


def test_default_cases_file_missing(setup, capsys):
    t, build, calls = setup
    rc, out, err = _run(["eval"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: cannot read cases file examples/eval/cases.json\n"
    assert calls == []


def test_bad_case_id(setup, capsys):
    t, build, calls = setup
    (t / "bad.json").write_text(
        json.dumps({"cases": [{"id": "C!", "sources": ["a.vtt"], "extraction_keys": []}]}),
        encoding="utf-8",
    )
    rc, out, err = _run(["eval", "--cases", "bad.json"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: cannot read cases file bad.json\n"
    assert calls == []


def test_no_case(setup, capsys):
    t, build, calls = setup
    rc, out, err = _run(["eval", "--cases", "cases.json", "--case", "nope"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: no case nope\n"
    assert calls == []


def test_no_cache_directory(setup, capsys):
    t, build, calls = setup
    rc, out, err = _run(["eval", "--cases", "cases.json", "--cache", "nodir"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: no cache directory nodir\n"
    assert calls == []


def test_missing_key_file(setup, capsys):
    t, build, calls = setup
    os.remove(str(t / "ek.json"))
    expected_path = os.path.join(os.getcwd(), "ek.json")
    rc, out, err = _run(["eval", "--cases", "cases.json"], build, capsys)
    assert rc == 3
    assert out == ""
    assert err == "factpull: c: no file " + expected_path + "\n"
    assert calls == []
    assert not os.path.exists(os.path.join(os.getcwd(), "eval-results"))
    assert not (t / "eval-results").exists()


def test_load_cases(setup):
    t, build, calls = setup
    base = str(t)
    result = eval_task.load_cases(os.path.join(base, "cases.json"))
    assert result == {
        "cases": [
            {
                "id": "c",
                "sources": [os.path.normpath(os.path.join(base, "a.vtt"))],
                "extraction_keys": [os.path.normpath(os.path.join(base, "ek.json"))],
                "disagreement_key": None,
            }
        ],
        "not_scored": [],
    }