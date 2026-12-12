# hotdocs-criterion: sha256:ee09dfdecd4cf2af5e7282cf78e27701941decb4678c57b9fc0483c398602d5c
"""AC-LMOD-004: with a repo_root that has no gen directory, model_ledger falls
back to the tool root's fp-records and record-loader."""

import inspect
import types
from pathlib import Path

import ledger_modeler


def _tool_root():
    here = Path(ledger_modeler.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    return gen.parent


def _defining_file(cls):
    return Path(inspect.getfile(cls)).resolve()


def test_ac_lmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    tool_root = _tool_root()
    fp_records_path = (tool_root / "gen" / "fp-records" / "fp_records.py").resolve()
    record_loader_path = (tool_root / "gen" / "record-loader" / "record_loader.py").resolve()
    assert fp_records_path.is_file()
    assert record_loader_path.is_file()

    ledger = types.SimpleNamespace(runs=[], observations=[], events=[])
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(ledger, detection, repo_root=str(r))
    model, batches = result

    model_cls = type(model)
    assert model_cls.__name__ == "LogicalModel"
    assert _defining_file(model_cls) == fp_records_path

    batches = list(batches)
    # One batch per table, in table order, even when every table is empty.
    assert len(batches) == len(ledger_modeler.FIXED)
    for batch in batches:
        batch_cls = type(batch)
        assert batch_cls.__name__ == "RowBatch"
        assert _defining_file(batch_cls) == record_loader_path

    # The temporary repo root was not given a gen directory by the call.
    assert not (r / "gen").exists()