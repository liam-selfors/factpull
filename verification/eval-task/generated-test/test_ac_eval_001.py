# hotdocs-criterion: sha256:4729a37093cb8ca128692b892817434d4c2e4293166c2ff55edcae2fccec6ffd
import json
import os

import eval_task


USAGE = "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] [--case ID] [--cache DIR]\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _setup(t):
    (t / "cases.json").write_text(
        json.dumps({"cases": [{"id": "c", "sources": ["a.vtt"], "extraction_keys": ["ek.json"]}]}),
        encoding="utf-8",
    )
    (t / "a.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhello\n", encoding="utf-8")
    (t / "ek.json").write_text(json.dumps({"expected": [], "noise": []}), encoding="utf-8")
    (t / "bad.json").write_text(
        json.dumps({"cases": [{"id": "C!", "sources": ["a.vtt"], "extraction_keys": []}]}),
        encoding="utf-8",
    )


def _call(capsys, argv, calls):
    def build(workspace):
        calls.append(workspace)
        return 0

    capsys.readouterr()
    code = eval_task.main(argv, build=build, now=lambda: "2026-01-01T00:00:00Z")
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_ac_eval_001(tmp_path, monkeypatch, capsys):
    t = tmp_path
    _setup(t)
    monkeypatch.chdir(t)

    usage_argvs = [
        ["eval", "--runs"],
        ["eval", "--runs", "0"],
        ["eval", "--runs", "21"],
        ["eval", "--runs", "x"],
        ["eval", "--out", "a", "--out", "b"],
        ["eval", "extra"],
        ["eval", "--bogus"],
    ]
    for argv in usage_argvs:
        calls = []
        code, out, err = _call(capsys, argv, calls)
        assert code == 3, argv
        assert out == "", argv
        assert err == USAGE, argv
        assert calls == [], argv

    calls = []
    code, out, err = _call(capsys, ["eval", "--cases", "missing.json"], calls)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file missing.json\n"
    assert calls == []

    calls = []
    code, out, err = _call(capsys, ["eval"], calls)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file examples/eval/cases.json\n"
    assert calls == []

    calls = []
    code, out, err = _call(capsys, ["eval", "--cases", "bad.json"], calls)
    assert code == 3
    assert out == ""
    assert err == "factpull: cannot read cases file bad.json\n"
    assert calls == []

    calls = []
    code, out, err = _call(capsys, ["eval", "--cases", "cases.json", "--case", "nope"], calls)
    assert code == 3
    assert out == ""
    assert err == "factpull: no case nope\n"
    assert calls == []

    calls = []
    code, out, err = _call(capsys, ["eval", "--cases", "cases.json", "--cache", "nodir"], calls)
    assert code == 3
    assert out == ""
    assert err == "factpull: no cache directory nodir\n"
    assert calls == []

    # ek.json removed
    ek_text = (t / "ek.json").read_text(encoding="utf-8")
    os.remove(str(t / "ek.json"))
    calls = []
    code, out, err = _call(capsys, ["eval", "--cases", "cases.json"], calls)
    assert code == 3
    assert out == ""
    candidates = {
        "factpull: c: no file " + os.path.join(os.path.abspath(str(t)), "ek.json") + "\n",
        "factpull: c: no file " + os.path.join(os.path.realpath(str(t)), "ek.json") + "\n",
        "factpull: c: no file " + os.path.join(os.getcwd(), "ek.json") + "\n",
    }
    assert err in candidates, err
    assert calls == []
    assert not os.path.exists(str(t / "eval-results"))

    # ek.json restored
    (t / "ek.json").write_text(ek_text, encoding="utf-8")
    tabs = os.path.abspath(str(t))
    result = eval_task.load_cases(os.path.join(tabs, "cases.json"))
    expected = {
        "cases": [
            {
                "id": "c",
                "sources": [os.path.join(tabs, "a.vtt")],
                "extraction_keys": [os.path.join(tabs, "ek.json")],
                "disagreement_key": None,
            }
        ],
        "not_scored": [],
    }
    assert result == expected