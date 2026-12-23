# hotdocs-criterion: sha256:1106193c0c3a10b8a0d5f34b2e6400e62ffea834298c71a87a230aa17c93c65b
import re
import subprocess
from pathlib import Path

import pytest

import llm_client


SUCCESS_STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'
FAILURE_STDOUT = '{"is_error": true, "result": "x"}'


def make_stub(returncode, stdout, stderr, calls):
    def stub(argv, **kwargs):
        calls.append((list(argv), dict(kwargs)))
        return subprocess.CompletedProcess(
            args=argv, returncode=returncode, stdout=stdout, stderr=stderr
        )

    return stub


def test_ac_llm_003_cache_written_and_reused(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    assert list(d.iterdir()) == []

    calls = []
    stub = make_stub(0, SUCCESS_STDOUT, "", calls)

    first = llm_client.call(
        "s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub
    )
    second = llm_client.call(
        "s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub
    )

    assert first == {"facts": []}
    assert second == {"facts": []}
    assert len(calls) == 1

    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    cache_file = d / k[:2] / (k + ".json")
    assert cache_file.is_file()
    assert cache_file.read_text(encoding="utf-8") == '{"model": "m", "response": {"facts": []}}'


def test_ac_llm_003_cache_key_shape_and_model_sensitivity():
    k = llm_client.cache_key("m", "s", "p", {"type": "object"})
    assert isinstance(k, str)
    assert re.fullmatch(r"[0-9a-f]{64}", k) is not None
    k2 = llm_client.cache_key("m2", "s", "p", {"type": "object"})
    assert k != k2


def test_ac_llm_003_failed_call_writes_nothing(tmp_path):
    d2 = tmp_path / "cache2"
    d2.mkdir()

    calls = []
    stub = make_stub(1, FAILURE_STDOUT, "", calls)

    with pytest.raises(llm_client.LlmError):
        llm_client.call(
            "s", "p", {"type": "object"}, model="m", cache_dir=str(d2), runner=stub
        )

    files = [p for p in Path(d2).rglob("*") if p.is_file()]
    assert files == []