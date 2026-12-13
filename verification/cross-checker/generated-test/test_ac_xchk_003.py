# hotdocs-criterion: sha256:0bba911903c04762525e932e11ef0f2499373ad1896c2a4375044782ede09622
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
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    script_dir = tmp_path / "bin"
    script_dir.mkdir()
    log_path = tmp_path / "calls.log"
    script_path = script_dir / "fake_claude"

    payload = (
        '{"type": "result", "is_error": false, "structured_output": '
        '{"checks": [{"n": 1, "verdict": "disagrees", "column": "item", "confidence": 0.9}]}}'
    )
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdin.read()\n"
        + "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        + "    f.write('called\\n')\n"
        + "sys.stdout.write(" + repr(payload) + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source)
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script_path))

    claim = types.SimpleNamespace(
        claim_key="k1",
        kind="entity",
        entity_type="decision",
        entity_name="case material",
        subject=None,
        current_value="true",
    )
    table = {"source_id": "s", "entity": "t", "columns": ["item"], "rows": [["case material"]]}

    result = cross_checker.find_cross_source([claim], [table], [], model="m", repo_root=str(r))

    assert len(result) == 1
    finding = result[0]
    assert field(finding, "claim_key") == "k1"
    assert field(finding, "row") == 1
    assert field(finding, "column") == "item"

    assert log_path.exists()
    assert log_path.read_text().splitlines() == ["called"]