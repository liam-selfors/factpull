# hotdocs-criterion: sha256:6eb88db635b0438df9de0358fe2428f6cafa015facf3571025d6e60d51a66cef
"""AC-DISC2-023: active_runs picks the runs of each source's current version,
read with the model and prompt of its latest run, plus corrections of that
version."""

import discrepancy_detector


def make_run(run_id, source_id, content_hash, model, prompt_version, started_at, kind="extraction"):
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


def build_runs():
    r0 = make_run("r0", "b.eml", "h10", "m", "p0", "2026-12-20T09:00:00Z")
    r1 = make_run("r1", "b.eml", "h10", "m", "p", "2026-12-20T10:00:00Z")
    r2 = make_run("r2", "b.eml", "h12", "m", "p", "2026-12-20T11:00:00Z")
    rc = make_run("rc", "b.eml", "h10", None, None, "2026-12-20T12:00:00Z", kind="correction")
    ra = make_run("ra", "a.eml", "ha", "m", "p", "2026-12-20T10:00:00Z")
    return [r0, r1, r2, rc, ra]


def test_back_to_earlier_version_keeps_latest_prompt_runs_and_corrections():
    result = discrepancy_detector.active_runs(build_runs(), {"b.eml": "h10", "a.eml": "ha"})
    assert set(result) == {"r1", "rc", "ra"}


def test_newer_version_only():
    result = discrepancy_detector.active_runs(build_runs(), {"b.eml": "h12"})
    assert set(result) == {"r2"}


def test_empty_input():
    result = discrepancy_detector.active_runs([], {})
    assert set(result) == set()