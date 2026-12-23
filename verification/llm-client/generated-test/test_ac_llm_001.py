# hotdocs-criterion: sha256:e83ea433c67a693daad8bbbfec3e9d092bab2267d5248d2ede255d28cebe5e8a
import subprocess

import llm_client


STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'


class Stub:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), dict(kwargs)))
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout=STDOUT, stderr="")


def test_call_runs_exact_command_and_returns_structured_output():
    stub = Stub()
    environ = {"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "FACTPULL_CLAUDE": "/opt/claude"}

    result = llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert result == {"facts": []}
    assert len(stub.calls) == 1
    argv, kwargs = stub.calls[0]
    assert argv == [
        "/opt/claude", "-p", "--model", "claude-sonnet-5-5", "--tools", "", "--safe-mode",
        "--settings", '{"verbose":false}',
        "--output-format", "json",
        "--json-schema", '{"required":["facts"],"type":"object"}',
        "--system-prompt", "Be exact.",
    ]
    assert kwargs["input"] == "Text here"
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["timeout"] == 30
    assert dict(kwargs["env"]) == {"PATH": "/bin", "FACTPULL_CLAUDE": "/opt/claude"}
    assert "ANTHROPIC_API_KEY" in environ


def test_call_defaults_command_to_claude():
    stub = Stub()
    environ = {}

    result = llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert result == {"facts": []}
    assert len(stub.calls) == 1
    argv, _kwargs = stub.calls[0]
    assert argv[0] == "claude"