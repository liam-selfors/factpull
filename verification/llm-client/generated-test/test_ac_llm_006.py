# hotdocs-criterion: sha256:5d6356ecb6dea7fdebb71f37709042c7afd85bf9d3ad69e811ed06c26338473f
import json
import subprocess
from pathlib import Path

import pytest

import llm_client


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def cache_path(d, key):
    return Path(d) / key[:2] / (key + ".json")


def test_reply_lone_surrogates_are_cleaned_and_cached(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    # Each escape is a literal backslash, "u" and four hex digits in the JSON text.
    stdout = (
        '{"type": "result", "is_error": false, "result": "", '
        '"structured_output": {"facts": [{"entity_name": "Jos\\ud83d", '
        '"\\udc80k": ["a\\ude00"]}]}}'
    )
    assert "\\ud83d" in stdout

    calls = []

    def stub(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    result = llm_client.call(
        "s", "p", {"type": "object"}, model="m", cache_dir=str(d), runner=stub
    )

    expected = {"facts": [{"entity_name": "Jos\ufffd", "\ufffdk": ["a\ufffd"]}]}
    assert result == expected
    assert len(calls) == 1

    key = llm_client.cache_key("m", "s", "p", {"type": "object"})
    path = cache_path(d, key)
    assert path.is_file()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["response"] == expected


def test_cached_reply_lone_surrogates_are_cleaned(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    key = llm_client.cache_key("m", "s", "q", {"type": "object"})
    path = cache_path(d, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = '{"model": "m", "response": {"facts": [{"entity_name": "Bo\\ud83d"}]}}'
    assert "\\ud83d" in text
    path.write_text(text, encoding="utf-8")

    def failing_runner(*args, **kwargs):
        pytest.fail("runner must not be run when the reply is cached")

    result = llm_client.call(
        "s", "q", {"type": "object"}, model="m", cache_dir=str(d),
        runner=failing_runner,
    )

    assert result == {"facts": [{"entity_name": "Bo\ufffd"}]}