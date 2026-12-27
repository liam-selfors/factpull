# hotdocs-criterion: sha256:4561d4f9889cc73e7900d9a52085e462f24597befddcdd4f74e6e113c856ac8a
import os
import sys
from pathlib import Path

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + path
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db_path = str(ws / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + '"' + db_path.replace("\\", "\\\\") + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )

    root = _tool_root()
    monkeypatch.chdir(ws)

    code = build_task.main(["build"], repo_root=root)
    built = capsys.readouterr()
    assert code == 0, "build failed:\nSTDOUT:\n" + built.out + "\nSTDERR:\n" + built.err
    assert os.path.isfile(db_path)

    code = query_task.main(["query", "select count(*) from customers"], repo_root=root)
    out = capsys.readouterr()
    assert code == 0, "query failed: " + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert len(lines) == 2, out.out
    assert lines[-1] == "3"