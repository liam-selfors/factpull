# hotdocs-criterion: sha256:4401a5ea2bfbc9cf1f69f5a99b16c778fd1845a5eae906318a20f9010448e588
import ast
from pathlib import Path

import factpull_cli


def _write_fakes(root, log_path):
    build_dir = root / "gen" / "build-task"
    build_dir.mkdir(parents=True)
    build_src = (
        "def main(argv, *, repo_root=None):\n"
        "    with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "        fh.write(repr((list(argv), str(repo_root))) + '\\n')\n"
        "    return 7\n"
    )
    (build_dir / "build_task.py").write_text(build_src, encoding="utf-8")

    scan_dir = root / "gen" / "scan-task"
    scan_dir.mkdir(parents=True)
    scan_src = (
        "def main(argv, *, repo_root=None):\n"
        "    return None\n"
    )
    (scan_dir / "scan_task.py").write_text(scan_src, encoding="utf-8")


def test_ac_fpcli_001_routes_verbs_and_lists_table(tmp_path):
    root = tmp_path / "toolroot"
    root.mkdir()
    log_path = tmp_path / "calls.log"
    _write_fakes(root, log_path)

    build_result = factpull_cli.main(["build", "--workspace", "w"], tool_root=str(root))
    scan_result = factpull_cli.main(["scan"], tool_root=str(root))

    assert build_result == 7
    assert isinstance(build_result, int)
    assert scan_result == 0
    assert isinstance(scan_result, int)

    assert log_path.is_file(), "fake build_task.main was never called"
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    recorded_argv, recorded_root = ast.literal_eval(lines[0])
    assert recorded_argv == ["build", "--workspace", "w"]
    assert Path(recorded_root).resolve() == root.resolve()

    rows = factpull_cli.verbs()
    assert len(rows) == 4
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == 3
    assert [row[0] for row in rows] == ["init", "scan", "build", "query"]