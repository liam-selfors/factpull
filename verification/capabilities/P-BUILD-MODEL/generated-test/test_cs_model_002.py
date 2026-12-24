# hotdocs-criterion: sha256:e1e5bc75fdb61cd135a696bafc4645a1156f4073857b761868167b77d1a8a13c
import os
import sys
from pathlib import Path

import pytest

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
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
        "duckdb_path = " + repr(db_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(ws)
    root = _tool_root()

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    built = capsys.readouterr()
    assert int(code or 0) == 0, "build failed:\n" + built.out + "\n" + built.err
    assert os.path.isfile(db_path)

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(ws)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert int(code or 0) == 0, out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", out.out