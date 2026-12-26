# hotdocs-criterion: sha256:0c65bca53e73c545c071b4fb7a87234618ae4bd48c14c57ba55a5db94d6b17e8
import json
import os
from pathlib import Path

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routing_and_verbs(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "build_calls.log"

    build_src = (
        "import json\n"
        "import os\n"
        "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def main(argv, repo_root=None):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps([list(argv), os.fspath(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "build-task" / "build_task.py", build_src)
    _write(root / "gen" / "scan-task" / "scan_task.py", scan_src)

    tool_root = str(root)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=tool_root)
    scan_result = factpull_cli.main(["scan"], tool_root=tool_root)

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert os.path.realpath(recorded_root) == os.path.realpath(tool_root)
    assert str(recorded_root) == tool_root

    rows = factpull_cli.verbs()
    assert len(rows) == 11
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3

    verb_names = [row[0] for row in rows]
    assert verb_names == [
        "init",
        "scan",
        "build",
        "query",
        "discrepancies",
        "resolve",
        "report",
        "review",
        "history",
        "eval",
        "export",
    ]

    components = {row[0]: row[1] for row in rows}
    assert components["discrepancies"] == "discrepancy-task"
    assert components["resolve"] == "discrepancy-task"
    assert components["report"] == "report-task"
    assert components["review"] == "report-task"
    assert components["history"] == "report-task"
    assert components["eval"] == "eval-task"
    assert components["export"] == "export-task"