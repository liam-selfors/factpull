# hotdocs-criterion: sha256:eb0f986446bdb17523a20dca488b48b7b07d1d5b3861a037e7a83718ff530c54
import os

import query_task


def _write_toml(workspace, text):
    os.makedirs(workspace, exist_ok=True)
    with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as fh:
        fh.write(text)


def _empty_repo_root(tmp_path):
    # A repo_root with no gen/ directory, so dependencies come from the tool root.
    root = tmp_path / "repo"
    root.mkdir()
    return str(root)


def test_missing_duckdb_file_returns_1_and_asks_for_build(tmp_path, capsys):
    workspace = str(tmp_path / "ws")
    _write_toml(
        workspace,
        "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"missing.duckdb"' + "\n",
    )
    assert not os.path.exists(os.path.join(workspace, "missing.duckdb"))

    rc = query_task.main(
        ["query", "select 1", "--workspace", workspace],
        repo_root=_empty_repo_root(tmp_path),
    )
    captured = capsys.readouterr()

    assert rc == 1
    assert "run factpull build first" in captured.err


def test_postgres_target_returns_3_and_says_duckdb_only(tmp_path, capsys):
    workspace = str(tmp_path / "ws")
    _write_toml(
        workspace,
        "[output]\n"
        + "target = " + '"postgres"' + "\n"
        + "postgres_url = " + '"postgresql://db/x"' + "\n",
    )

    rc = query_task.main(
        ["query", "select 1", "--workspace", workspace],
        repo_root=_empty_repo_root(tmp_path),
    )
    captured = capsys.readouterr()

    assert rc == 3
    assert "only the duckdb target" in captured.err