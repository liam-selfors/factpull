# hotdocs-criterion: sha256:c9fb1030ee6b61a5dd6cbfe356fccb1498dad0d5cab3094bcc8ff21d0682628a
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import report_task


REPORT_USAGE = (
    "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] "
    "[--json] [--workspace DIR]\n"
)
REVIEW_USAGE = (
    "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(report_task.__file__).resolve().parents if p.name == "gen")


def _repo_root():
    return str(_gen_dir().parent)


def _fp_config():
    base = _gen_dir() / "fp-config"
    path = base / "fp_config.py"
    if not path.is_file():
        path = base / "fp_config" / "__init__.py"
    return load_module(str(path), "fp_config")


REPORT_BAD = [
    ["report", "--since"],
    ["report", "--json", "--json"],
    ["report", "extra"],
    ["report", "--bogus"],
    ["report", "--since", "2026-02-30"],
    ["report", "--until", "21-12-2026"],
    ["report", "--since", "2026-12-21", "--until", "2026-12-20"],
]

REVIEW_BAD = [
    ["review", "--below"],
    ["review", "--below", "0"],
    ["review", "--below", "1.5"],
    ["review", "--below", "abc"],
    ["review", "--below", "0.5", "--below", "0.6"],
    ["review", "x"],
]


@pytest.mark.parametrize("args", REPORT_BAD)
def test_report_usage_errors(args, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    rc = report_task.main(args + ["--workspace", str(e)], repo_root=_repo_root())
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == REPORT_USAGE


@pytest.mark.parametrize("args", REVIEW_BAD)
def test_review_usage_errors(args, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    rc = report_task.main(args + ["--workspace", str(e)], repo_root=_repo_root())
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == REVIEW_USAGE


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_database(verb, tmp_path, capsys):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(db_path)
    capsys.readouterr()
    rc = report_task.main([verb, "--workspace", str(ws)], repo_root=_repo_root())
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_claims_tables(verb, tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    db_file = str(tmp_path / "other.duckdb")
    con = duckdb.connect(db_file)
    con.execute("CREATE TABLE main.t (x INTEGER)")
    con.close()
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr(db_file) + "\n", encoding="utf-8"
    )
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert db_path == db_file
    capsys.readouterr()
    rc = report_task.main([verb, "--workspace", str(ws)], repo_root=_repo_root())
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == (
        "factpull: no claims in "
        + db_path
        + "; build with conversation or document sources first\n"
    )