# hotdocs-criterion: sha256:d845c9b41a776aefd2f27510c181e4dba34a5e39723068274ca496c82103f318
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
NOW = "2026-01-01T00:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(
        p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
    )


def repo_root():
    return str(gen_dir().parent)


def load_fp_config():
    base = gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    return load_module(str(path), "fp_config")


def run_main(argv):
    return discrepancy_task.main(argv, repo_root=repo_root(), now=NOW)


DISCREPANCIES_BAD = [
    ["discrepancies", "--kind"],
    ["discrepancies", "--json", "--json"],
    ["discrepancies", "extra"],
    ["discrepancies", "--bogus"],
]

RESOLVE_BAD = [
    ["resolve"],
    ["resolve", "--accept"],
    ["resolve", "d1"],
    ["resolve", "d1", "--accept", "--reopen"],
    ["resolve", "d1", "--value"],
    ["resolve", "d1", "--accept", "x"],
]


@pytest.mark.parametrize("argv", DISCREPANCIES_BAD)
def test_discrepancies_usage_errors(tmp_path, capsys, argv):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    code = run_main(argv + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == DISCREPANCIES_USAGE


@pytest.mark.parametrize("argv", RESOLVE_BAD)
def test_resolve_usage_errors(tmp_path, capsys, argv):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    code = run_main(argv + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == RESOLVE_USAGE


def test_no_database_file(tmp_path, capsys):
    fp_config = load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(db_path)

    capsys.readouterr()
    code = run_main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


def test_database_without_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    fp_config = load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    db_file = tmp_path / "data" / "other.duckdb"
    db_file.parent.mkdir()
    con = duckdb.connect(str(db_file))
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    toml_text = "[output]\nduckdb_path = " + json.dumps(str(db_file)) + "\n"
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert os.path.exists(db_path)

    capsys.readouterr()
    code = run_main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )