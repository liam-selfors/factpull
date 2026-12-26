# hotdocs-criterion: sha256:3111f71771781c5ca3d36098f016873280cd36342fe485e23a75f7c461fb3952
import importlib.util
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
    )


def _load_fp_config():
    base = _gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    if "fp_config" in sys.modules:
        existing = sys.modules["fp_config"]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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
def test_discrepancies_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    rc = discrepancy_task.main(args + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert rc == 3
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
def test_resolve_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "empty"
    e.mkdir()
    rc = discrepancy_task.main(args + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == RESOLVE_USAGE
    assert list(e.iterdir()) == []


def test_no_database(tmp_path, capsys):
    fp_config = _load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    duckdb_path = field(field(config, "output"), "duckdb_path")
    assert not Path(duckdb_path).exists()

    rc = discrepancy_task.main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no database at " + duckdb_path + "; run factpull build first\n"


def test_database_without_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = str(tmp_path / "data.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr(db_path) + "\n", encoding="utf-8"
    )

    rc = discrepancy_task.main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )