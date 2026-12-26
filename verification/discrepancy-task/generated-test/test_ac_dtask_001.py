# hotdocs-criterion: sha256:991da624478aef9702aca163923e1e2027057a631e9b7a6d030789996ac89230
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import discrepancy_task


DISCREPANCIES_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
    )


def _fp_config():
    base = _gen_dir() / "fp-config"
    path = base / "fp_config.py"
    if not path.is_file():
        path = base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_config")


@pytest.mark.parametrize(
    "args",
    [
        ["discrepancies", "--kind"],
        ["discrepancies", "--json", "--json"],
        ["discrepancies", "extra"],
        ["discrepancies", "--bogus"],
    ],
)
def test_discrepancies_usage_errors(args, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(
        args + ["--workspace", str(e)], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == DISCREPANCIES_USAGE
    assert list(e.iterdir()) == []


@pytest.mark.parametrize(
    "args",
    [
        ["resolve"],
        ["resolve", "--accept"],
        ["resolve", "d1"],
        ["resolve", "d1", "--accept", "--reopen"],
        ["resolve", "d1", "--value"],
        ["resolve", "d1", "--accept", "x"],
    ],
)
def test_resolve_usage_errors(args, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(
        args + ["--workspace", str(e)], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == RESOLVE_USAGE
    assert list(e.iterdir()) == []


def test_no_database(tmp_path, capsys):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    ws_abs = os.path.abspath(str(ws))
    expected_path = os.path.join(ws_abs, "factpull.duckdb")
    assert not os.path.exists(expected_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(
        ["discrepancies", "--workspace", ws_abs], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no database at " + expected_path + "; run factpull build first\n"
    )


def test_no_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    ws = tmp_path / "ws"
    ws.mkdir()
    ws_abs = os.path.abspath(str(ws))
    db_path = os.path.join(os.path.abspath(str(tmp_path)), "data", "only_t.duckdb")
    os.makedirs(os.path.dirname(db_path))
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(db_path) + "\n", encoding="utf-8"
    )
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(
        ["discrepancies", "--workspace", ws_abs], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )