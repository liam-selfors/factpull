# hotdocs-criterion: sha256:48f7d90d8fd1e09c8b4942116f13fd19e97515381910ec435e5d5c3d249862bf
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import discrepancy_task


DISC_USAGE = "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen)"
    " [--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")


def repo_root():
    return str(gen_dir().parent)


def load_fp_config():
    base = gen_dir() / "fp-config"
    path = base / "fp_config.py" if (base / "fp_config.py").is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_config")


DISC_CASES = [
    ["discrepancies", "--kind"],
    ["discrepancies", "--json", "--json"],
    ["discrepancies", "extra"],
    ["discrepancies", "--bogus"],
]

RESOLVE_CASES = [
    ["resolve"],
    ["resolve", "--accept"],
    ["resolve", "d1"],
    ["resolve", "d1", "--accept", "--reopen"],
    ["resolve", "d1", "--value"],
    ["resolve", "d1", "--accept", "x"],
]


@pytest.mark.parametrize("args", DISC_CASES)
def test_discrepancies_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    argv = list(args) + ["--workspace", str(e)]
    code = discrepancy_task.main(argv, repo_root=repo_root())
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == DISC_USAGE


@pytest.mark.parametrize("args", RESOLVE_CASES)
def test_resolve_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    argv = list(args) + ["--workspace", str(e)]
    code = discrepancy_task.main(argv, repo_root=repo_root())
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

    code = discrepancy_task.main(["discrepancies", "--workspace", str(ws)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


def test_database_without_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = str(tmp_path / "data" / "other.duckdb")
    os.makedirs(os.path.dirname(db_path))
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    toml_text = "[output]\n" + "duckdb_path = " + json.dumps(db_path) + "\n"
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    code = discrepancy_task.main(["discrepancies", "--workspace", str(ws)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in " + db_path
        + "; build with conversation or document sources first\n"
    )