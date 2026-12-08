# hotdocs-criterion: sha256:3b1474b02cbc22ece717bfc0b6315dc1d808b5bd1dab46e1b70c25cf03c27329
import os

import scan_task


def test_ac_scan_005_falls_back_to_tool_root_when_repo_root_has_no_gen(tmp_path, capsys):
    r = tmp_path / "r"
    r.mkdir()
    d = tmp_path / "d"
    d.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    ws = d / "ws"

    rc = scan_task.main(["init", str(ws)], repo_root=str(r))
    assert rc == 0
    assert os.path.isfile(str(ws / "factpull.toml"))

    capsys.readouterr()

    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=str(r))
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, "expected stdout output from scan"
    assert lines[-1] == "0 new, 0 changed, 0 unchanged, 0 removed"