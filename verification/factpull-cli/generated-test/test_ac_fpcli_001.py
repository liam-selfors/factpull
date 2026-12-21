# hotdocs-criterion: sha256:7ee2e326f39263bd1a06cdcfb37e9e358ebc83cd88885b2c31ee829191b4608d
import json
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
        "\n"
        "def main(argv, *, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps([list(argv), str(repo_root)]) + '\\n')\n"
        "    return 7\n"
    )
    _write(root / "gen" / "build-task" / "build_task.py", build_src)

    scan_src = (
        "def main(argv, *, repo_root=None):\n"
        "    return None\n"
    )
    _write(root / "gen" / "scan-task" / "scan_task.py", scan_src)

    root_str = str(root)

    rc_build = factpull_cli.main(["build", "--workspace", "w"], tool_root=root_str)
    rc_scan = factpull_cli.main(["scan"], tool_root=root_str)

    assert rc_build == 7
    assert isinstance(rc_build, int)
    assert rc_scan == 0
    assert isinstance(rc_scan, int)

    assert log_path.is_file()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = json.loads(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert str(Path(recorded_root)) == str(Path(root_str))

    rows = factpull_cli.verbs()
    assert len(rows) == 10
    for row in rows:
        assert len(tuple(row)) == 3
    names = [tuple(row)[0] for row in rows]
    assert names == [
        "init", "scan", "build", "query", "discrepancies", "resolve",
        "report", "review", "history", "eval",
    ]
    components = {tuple(row)[0]: tuple(row)[1] for row in rows}
    assert components["discrepancies"] == "discrepancy-task"
    assert components["resolve"] == "discrepancy-task"
    assert components["report"] == "report-task"
    assert components["review"] == "report-task"
    assert components["history"] == "report-task"
    assert components["eval"] == "eval-task"