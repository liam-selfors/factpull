# hotdocs-criterion: sha256:b7ceb2543d2bfd40bbd71a24f0bddd93ae7c880c9636c9c7fa26eac8ecd3f799
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import discrepancy_task


DISC_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen)"
    " [--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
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


def _gen_dir():
    return next(
        p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
    )


def _tool_root():
    return str(_gen_dir().parent)


def _fp_config():
    base = _gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_config")


def _run(capsys, argv):
    capsys.readouterr()
    code = discrepancy_task.main(argv, repo_root=_tool_root(), now=NOW)
    out, err = capsys.readouterr()
    return code, out, err


@pytest.mark.parametrize(
    "args",
    [
        ["discrepancies", "--kind"],
        ["discrepancies", "--json", "--json"],
        ["discrepancies", "extra"],
        ["discrepancies", "--bogus"],
    ],
)
def test_discrepancies_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    code, out, err = _run(capsys, args + ["--workspace", str(e)])
    assert code == 3
    assert out == ""
    assert err == DISC_USAGE
    assert os.listdir(str(e)) == []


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
def test_resolve_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    code, out, err = _run(capsys, args + ["--workspace", str(e)])
    assert code == 3
    assert out == ""
    assert err == RESOLVE_USAGE
    assert os.listdir(str(e)) == []


def test_no_database(tmp_path, capsys):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    duckdb_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(duckdb_path)

    code, out, err = _run(capsys, ["discrepancies", "--workspace", str(ws)])
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + duckdb_path + "; run factpull build first\n"


def test_no_discrepancy_table(tmp_path, capsys):
    import duckdb

    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = str(tmp_path / "data" / "other.duckdb")
    os.makedirs(os.path.dirname(db_path))
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    toml = "[output]\n" + "duckdb_path = " + repr(db_path) + "\n"
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    fp_config = _fp_config()
    config = fp_config.load_config(str(ws))
    configured = field(field(config, "output"), "duckdb_path")
    assert configured == db_path

    code, out, err = _run(capsys, ["discrepancies", "--workspace", str(ws)])
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + configured
        + "; build with conversation or document sources first\n"
    )