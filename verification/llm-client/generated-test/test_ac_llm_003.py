# hotdocs-criterion: sha256:550a549e5322ac4b83db3c4f32dcee6d627e20e0e7a66b3381f5c27403d43a6a
import re
import subprocess
from pathlib import Path

import pytest

import llm_client


SCHEMA = {"type": "object"}
OK_STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'


def make_stub(returncode, stdout, stderr, calls):
    def stub(argv, *args, **kwargs):
        calls.append((list(argv), args, dict(kwargs)))
        return subprocess.CompletedProcess(
            args=argv, returncode=returncode, stdout=stdout, stderr=stderr
        )

    return stub


def test_ac_llm_003_cache_written_and_reused(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    calls = []
    stub = make_stub(0, OK_STDOUT, "", calls)

    first = llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub)
    second = llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub)

    assert first == {"facts": []}
    assert second == {"facts": []}
    assert len(calls) == 1

    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    path = d / k[:2] / (k + ".json")
    assert path.is_file()
    assert path.read_text(encoding="utf-8") == '{"model": "m", "response": {"facts": []}}'


def test_ac_llm_003_cache_key_shape_and_model_sensitivity():
    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    assert isinstance(k, str)
    assert re.fullmatch(r"[0-9a-f]{64}", k)
    k2 = llm_client.cache_key("m2", "s", "p", {"type": "object"})
    assert k != k2


def test_ac_llm_003_failed_call_writes_nothing(tmp_path):
    d2 = tmp_path / "cache2"
    d2.mkdir()
    calls = []
    stub = make_stub(1, '{"is_error": true, "result": "x"}', "", calls)

    with pytest.raises(llm_client.LlmError):
        llm_client.call("s", "p", {"type": "object"}, model="m", cache_dir=str(d2), runner=stub)

    files = [p for p in Path(d2).rglob("*") if p.is_file()]
    assert files == []