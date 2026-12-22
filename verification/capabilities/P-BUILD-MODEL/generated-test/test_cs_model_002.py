# hotdocs-criterion: sha256:4c1953e64af4ec80f6c93eda55f044f41c13186d11a0adeb508623a12bb1d5e3
import os
import sys

import factpull_cli


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["build", "--workspace", str(ws)])
    built = capsys.readouterr()
    assert int(code or 0) == 0, "build failed:\nstdout:\n" + built.out + "\nstderr:\n" + built.err
    assert (ws / "factpull.duckdb").is_file()

    code = factpull_cli.main(["query", "select count(*) from customers", "--workspace", str(ws)])
    out = capsys.readouterr()
    assert int(code or 0) == 0, "query failed:\nstderr:\n" + out.err
    lines = out.out.splitlines()
    assert len(lines) == 2, repr(out.out)
    assert lines[1] == "3", repr(out.out)