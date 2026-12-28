# hotdocs-criterion: sha256:c29a3911ba5f73ecf1cc21b00bcc26d9664d6a65600062573ec96e7c297941d5
import discrepancy_detector


def _run(run_id, source_id, content_hash, model, prompt_version, started_at, kind="extraction"):
    return {
        "run_id": run_id,
        "kind": kind,
        "source_id": source_id,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def _runs():
    r0 = _run("r0", "b.eml", "h10", "m", "p0", "2026-12-20T09:00:00Z")
    r1 = _run("r1", "b.eml", "h10", "m", "p", "2026-12-20T10:00:00Z")
    r2 = _run("r2", "b.eml", "h12", "m", "p", "2026-12-20T11:00:00Z")
    rc = _run("rc", "b.eml", "h10", None, None, "2026-12-20T12:00:00Z", kind="correction")
    ra = _run("ra", "a.eml", "ha", "m", "p", "2026-12-20T10:00:00Z")
    return [r0, r1, r2, rc, ra]


def test_ac_disc2_023_reverted_version_active_runs():
    result = discrepancy_detector.active_runs(_runs(), {"b.eml": "h10", "a.eml": "ha"})
    assert set(result) == {"r1", "rc", "ra"}
    assert isinstance(result, set)


def test_ac_disc2_023_newer_version_active_runs():
    result = discrepancy_detector.active_runs(_runs(), {"b.eml": "h12"})
    assert set(result) == {"r2"}
    assert isinstance(result, set)


def test_ac_disc2_023_empty():
    result = discrepancy_detector.active_runs([], {})
    assert result == set()
    assert isinstance(result, set)