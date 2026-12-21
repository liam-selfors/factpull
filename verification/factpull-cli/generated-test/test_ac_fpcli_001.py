# hotdocs-criterion: sha256:b47345c6f15c02d0497d428508c96f08f9ea943c2229175d9f6d62209b08f753
import ast
from pathlib import Path

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_fpcli_001_routes_verbs_and_lists_table(tmp_path):
    root_path = tmp_path / "root"
    root_path.mkdir()
    root = str(root_path)
    log_path = tmp_path / "build_calls.log"

    build_src = (
        "def main(argv, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(repr((list(argv), str(repo_root))) + '\\n')\n"
        "    return 7\n"
    )
    _write(root_path / "gen" / "build-task" / "build_task.py", build_src)

    scan_src = (
        "def main(argv, repo_root=None):\n"
        "    return None\n"
    )
    _write(root_path / "gen" / "scan-task" / "scan_task.py", scan_src)

    rc_build = factpull_cli.main(["build", "--workspace", "w"], tool_root=root)
    rc_scan = factpull_cli.main(["scan"], tool_root=root)

    assert rc_build == 7
    assert isinstance(rc_build, int)
    assert rc_scan == 0
    assert isinstance(rc_scan, int)

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = ast.literal_eval(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert str(Path(recorded_root)) == str(Path(root))

    rows = factpull_cli.verbs()
    assert len(rows) == 11
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3

    assert [row[0] for row in rows] == [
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