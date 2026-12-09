# hotdocs-criterion: sha256:b17cabb6a9c391e5d67300694e3d952e7186236058607a8eb4f6ac49cf57438f
import os
import re
import subprocess

import pytest

import llm_client


SUCCESS_STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'
SCHEMA = {"type": "object"}


def _make_stub(returncode, stdout, stderr, calls):
    def stub(argv, *args, **kwargs):
        calls.append({"argv": list(argv), "args": args, "kwargs": dict(kwargs)})
        return subprocess.CompletedProcess(
            args=argv, returncode=returncode, stdout=stdout, stderr=stderr
        )

    return stub


def _all_files(root):
    found = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            found.append(os.path.join(dirpath, name))
    return found


def test_successful_call_is_cached_and_second_call_does_not_run(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    assert _all_files(str(d)) == []

    calls = []
    stub = _make_stub(0, SUCCESS_STDOUT, "", calls)

    first = llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub)
    second = llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub)

    assert first == {"facts": []}
    assert second == {"facts": []}
    assert len(calls) == 1

    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    path = d / k[:2] / (k + ".json")
    assert path.is_file()
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    assert text == '{"model": "m", "response": {"facts": []}}'


def test_cache_key_shape_and_model_sensitivity():
    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    assert isinstance(k, str)
    assert re.fullmatch(r"[0-9a-f]{64}", k) is not None
    k2 = llm_client.cache_key("m2", "s", "p", {"type": "object"})
    assert k != k2


def test_failed_call_raises_and_writes_nothing(tmp_path):
    d2 = tmp_path / "d2"
    d2.mkdir()

    calls = []
    stub = _make_stub(1, '{"is_error": true, "result": "x"}', "", calls)

    with pytest.raises(llm_client.LlmError):
        llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d2), runner=stub)

    assert len(calls) == 1
    assert _all_files(str(d2)) == []