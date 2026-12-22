# hotdocs-criterion: sha256:2599c62a720d43ae87f69fdbfb16e10cbc5be1af8bd1a3bcea83322162d186ab
import json
import os

import pytest

import eval_task


USAGE = (
    "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] "
    "[--case ID] [--cache DIR]\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    t = str(tmp_path)
    with open(os.path.join(t, "cases.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"cases": [{"id": "c", "sources": ["a.vtt"], "extraction_keys": ["ek.json"]}]},
            f,
        )
    with open(os.path.join(t, "a.vtt"), "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nhello\n")
    with open(os.path.join(t, "ek.json"), "w", encoding="utf-8") as f:
        json.dump({"expected": [], "noise": []}, f)
    monkeypatch.chdir(t)
    calls = []

    def build(workspace):
        calls.append(workspace)
        return 0

    return t, calls, build


def run_main(argv, build, t, capsys):
    capsys.readouterr()
    code = eval_task.main(list(argv), repo_root=t, build=build)
    out, err = capsys.readouterr()
    return code, out, err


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
    t, calls, build = setup
    code, out, err = run_main(argv, build, t, capsys)
    assert code == 3
    assert out == ""
    assert err == USAGE
    assert calls == []


def test_missing_cases_file(setup, capsys):
    t, calls, build = setup
    code, out, err = run_main(["eval", "--cases", "missing.json"], build, t, capsys)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file missing.json\n"
    assert calls == []


def test_default_cases_file_missing(setup, capsys):
    t, calls, build = setup
    code, out, err = run_main(["eval"], build, t, capsys)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file examples/eval/cases.json\n"
    assert calls == []


def test_bad_case_id(setup, capsys):
    t, calls, build = setup
    with open(os.path.join(t, "bad.json"), "w", encoding="utf-8") as f:
        json.dump({"cases": [{"id": "C!", "sources": ["a.vtt"], "extraction_keys": []}]}, f)
    code, out, err = run_main(["eval", "--cases", "bad.json"], build, t, capsys)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file bad.json\n"
    assert calls == []


def test_no_such_case(setup, capsys):
    t, calls, build = setup
    code, out, err = run_main(
        ["eval", "--cases", "cases.json", "--case", "nope"], build, t, capsys
    )
    assert code == 3
    assert out == ""
    assert err == "factpull: no case nope\n"
    assert calls == []


def test_no_cache_directory(setup, capsys):
    t, calls, build = setup
    code, out, err = run_main(
        ["eval", "--cases", "cases.json", "--cache", "nodir"], build, t, capsys
    )
    assert code == 3
    assert out == ""
    assert err == "factpull: no cache directory nodir\n"
    assert calls == []


def test_missing_key_file(setup, capsys):
    t, calls, build = setup
    os.remove(os.path.join(t, "ek.json"))
    code, out, err = run_main(["eval", "--cases", "cases.json"], build, t, capsys)
    assert code == 3
    assert out == ""
    expected_path = os.path.join(os.path.abspath(t), "ek.json")
    assert err == "factpull: c: no file " + expected_path + "\n"
    assert calls == []
    assert not os.path.exists(os.path.join(t, "eval-results"))


def test_load_cases(setup):
    t, calls, build = setup
    t_abs = os.path.abspath(t)
    result = eval_task.load_cases(os.path.join(t_abs, "cases.json"))
    assert result == {
        "cases": [
            {
                "id": "c",
                "sources": [os.path.join(t_abs, "a.vtt")],
                "extraction_keys": [os.path.join(t_abs, "ek.json")],
                "disagreement_key": None,
            }
        ],
        "not_scored": [],
    }
    assert calls == []