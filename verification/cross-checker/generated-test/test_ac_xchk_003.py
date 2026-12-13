# hotdocs-criterion: sha256:4968f468bdfdabb578ea09f9224834ea15af823b249fd4cfd642a3dd7dcd678a
import json
import os
import stat
import sys
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_xchk_003_llm_client_loaded_from_tool_root(tmp_path, monkeypatch):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    bindir = tmp_path / "bin"
    bindir.mkdir()
    log_path = tmp_path / "calls.log"
    script_path = bindir / "fake_claude"

    reply = json.dumps(
        {
            "type": "result",
            "is_error": False,
            "structured_output": {
                "checks": [
                    {"n": 1, "verdict": "disagrees", "column": "item", "confidence": 0.9}
                ]
            },
        }
    )

    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdin.read()\n"
        + "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        + "    f.write('called\\n')\n"
        + "sys.stdout.write(" + repr(reply) + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source)
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script_path))

    claim = types.SimpleNamespace(
        claim_key="k1",
        kind="entity",
        entity_type="decision",
        entity_name="case material",
        subject=None,
        current_value="true",
    )
    table = {
        "source_id": "s",
        "entity": "t",
        "columns": ["item"],
        "rows": [["case material"]],
    }

    findings = cross_checker.find_cross_source(
        [claim], [table], [], model="m", repo_root=str(r)
    )

    findings = list(findings)
    assert len(findings) == 1
    finding = findings[0]
    assert field(finding, "claim_key") == "k1"
    assert field(finding, "row") == 1
    assert field(finding, "column") == "item"

    assert log_path.is_file()
    lines = [line for line in log_path.read_text().splitlines() if line.strip()]
    assert lines == ["called"]

    # repo_root stayed without a gen directory: llm-client came from the tool root
    assert not (r / "gen").exists()