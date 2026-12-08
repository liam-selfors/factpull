# hotdocs-criterion: sha256:441ba36b25258b5903a3bf29f65191eabb2eabc03697904a1f449b2547f80917
import os
from pathlib import Path

import pytest

import scan_task


def _tool_root():
    gen = next(
        p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen"
    )
    return str(gen.parent)


def _has_toml_in_ancestry(start):
    current = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(current, "factpull.toml")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def test_scan_without_workspace_returns_3_with_config_error(
    tmp_path, monkeypatch, capsys
):
    d = tmp_path / "noworkspace"
    d.mkdir()
    if _has_toml_in_ancestry(str(d)):
        pytest.skip("a factpull.toml exists in an ancestor of the temp directory")
    monkeypatch.chdir(str(d))
    capsys.readouterr()

    rc = scan_task.main(["scan", "--workspace", str(d)], repo_root=_tool_root())

    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err.startswith("factpull: factpull.toml: "), captured.err


def test_scan_with_unknown_option_returns_3_with_usage(
    tmp_path, monkeypatch, capsys
):
    w = tmp_path / "ws"
    monkeypatch.chdir(str(tmp_path))
    repo_root = _tool_root()

    init_rc = scan_task.main(["init", str(w)], repo_root=repo_root)
    assert init_rc == 0
    assert (w / "factpull.toml").is_file()

    monkeypatch.chdir(str(w))
    capsys.readouterr()

    rc = scan_task.main(["scan", "--bogus"], repo_root=repo_root)

    captured = capsys.readouterr()
    assert rc == 3
    assert "usage: factpull scan" in captured.err, captured.err