# hotdocs-criterion: sha256:44981d67c1566b122c725e8f623d65c2eff18f324c441a65afaaf601273eae42
import os

import factpull_cli


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_read_001_scan_lists_each_source_with_its_kind(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    # Every table and key of factpull.toml is optional; sources.paths defaults to ["sources"].
    _write(str(workspace / "factpull.toml"), "")
    sources = workspace / "sources"
    sources.mkdir()
    _write(str(sources / "customers.csv"), "customer_id,name\n1,Ada\n2,Bob\n")
    _write(str(sources / "orders.json"), '[{"order_id": 7, "customer_id": 1}]\n')
    _write(
        str(sources / "app.log"),
        "2001-03-30 09:14:02 INFO deal D-101 approved\n"
        "2001-03-30 09:15:10 WARN deal D-102 pending\n",
    )
    _write(str(sources / "memo.md"), "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n")

    monkeypatch.chdir(str(workspace))
    capsys.readouterr()

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    lines = [line for line in captured.out.splitlines() if line.strip()]

    expected = [
        ("sources/customers.csv", "table"),
        ("sources/orders.json", "tree"),
        ("sources/app.log", "log"),
        ("sources/memo.md", "text"),
    ]
    for source_id, kind in expected:
        naming = [line for line in lines if source_id in line.split()]
        assert len(naming) == 1, (
            "expected exactly one line naming " + repr(source_id) + ", got " + repr(naming)
            + "\nfull output:\n" + captured.out
        )
        tokens = naming[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " does not name kind " + repr(kind) + ": " + repr(naming[0])
        )
        # The kind must not be confused with another of the four kinds.
        other_kinds = {"table", "tree", "log", "text"} - {kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names another kind: " + repr(naming[0])
        )