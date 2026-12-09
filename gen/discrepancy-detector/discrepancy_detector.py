"""Discrepancy Detector: finds where the facts in the ledger disagree."""

import dataclasses
import hashlib
import importlib.util
import os
import sys

KINDS = ("unstable", "value_conflict", "superseded", "low_support")

_DEP_SLUG = "fact-ledger"
_DEP_MODULE = "fact_ledger"


@dataclasses.dataclass(eq=True)
class Claim:
    claim_key: str
    kind: str
    entity_type: str
    entity_name: str
    subject: object
    target_name: object
    current_value: str
    support: int
    runs: int
    first_seen: str
    last_seen: str


@dataclasses.dataclass(eq=True)
class ClaimValue:
    claim_key: str
    value: str
    observations: int
    first_seen: str
    last_seen: str


@dataclasses.dataclass(eq=True)
class Discrepancy:
    discrepancy_id: str
    kind: str
    claim_key: str
    status: str
    values: list
    observation_ids: list
    source_ids: list
    suggested_check: str
    opened_at: object


@dataclasses.dataclass(eq=True)
class Detection:
    claims: list
    values: list
    discrepancies: list
    new_events: list


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load_dependency(repo_root):
    d = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(d, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _value_of(fact, normalize):
    if fact["kind"] == "attribute":
        v = fact["value"]
        if isinstance(v, bool):
            text = "true" if v else "false"
        else:
            text = str(v)
        return normalize(text)
    return "true"


def _active_run_ids(runs, current):
    latest = {}
    for run in runs:
        sid = _get(run, "source_id")
        if current.get(sid) == _get(run, "content_hash"):
            prev = latest.get(sid)
            if prev is None or _get(run, "started_at") >= _get(prev, "started_at"):
                latest[sid] = run
    active = []
    for run in runs:
        sid = _get(run, "source_id")
        if current.get(sid) != _get(run, "content_hash"):
            continue
        ref = latest[sid]
        if (_get(run, "model"), _get(run, "prompt_version")) == (
            _get(ref, "model"),
            _get(ref, "prompt_version"),
        ):
            active.append(_get(run, "run_id"))
    return active


def detect(ledger, current, *, now, repo_root="."):
    fl = _load_dependency(repo_root)
    normalize = _get(fl, "normalize")
    claim_key_fn = _get(fl, "claim_key")

    runs = _get(ledger, "runs")
    observations = _get(ledger, "observations")
    events = _get(ledger, "events")

    run_by_id = {_get(r, "run_id"): r for r in runs}
    active_runs = _active_run_ids(runs, current)
    active_set = set(active_runs)
    active_runs_by_source = {}
    for rid in active_runs:
        sid = _get(run_by_id[rid], "source_id")
        active_runs_by_source.setdefault(sid, []).append(rid)

    # Annotate observations.
    obs_info = []
    for obs in observations:
        fact = _get(obs, "fact")
        rid = _get(obs, "run_id")
        run = run_by_id[rid]
        obs_info.append(
            {
                "obs": obs,
                "fact": fact,
                "key": claim_key_fn(fact),
                "value": _value_of(fact, normalize),
                "run_id": rid,
                "source_id": _get(run, "source_id"),
                "started_at": _get(run, "started_at"),
                "active": rid in active_set,
            }
        )

    # Claims, in order of first active observation.
    claim_order = []
    active_by_key = {}
    for info in obs_info:
        if info["active"]:
            if info["key"] not in active_by_key:
                claim_order.append(info["key"])
                active_by_key[info["key"]] = []
            active_by_key[info["key"]].append(info)

    all_by_key = {}
    for info in obs_info:
        if info["key"] in active_by_key:
            all_by_key.setdefault(info["key"], []).append(info)

    # Values.
    values = []
    value_index = {}
    for info in obs_info:
        if info["key"] not in active_by_key:
            continue
        vk = (info["key"], info["value"])
        if vk not in value_index:
            cv = ClaimValue(
                claim_key=info["key"],
                value=info["value"],
                observations=0,
                first_seen=info["started_at"],
                last_seen=info["started_at"],
            )
            value_index[vk] = cv
            values.append(cv)
        cv = value_index[vk]
        cv.observations += 1
        cv.first_seen = min(cv.first_seen, info["started_at"])
        cv.last_seen = max(cv.last_seen, info["started_at"])

    # Events per discrepancy id.
    last_event = {}
    opened_at = {}
    resolved_value = {}
    for ev in events:
        did = _get(ev, "discrepancy_id")
        action = _get(ev, "action")
        last_event[did] = ev
        if action in ("opened", "reopened"):
            opened_at[did] = _get(ev, "at")
        if action == "resolved":
            resolved_value[did] = _get(ev, "value")

    claims = []
    discrepancies = []
    new_events = []
    detected = set()

    def make_event(did, action, fingerprint, note=None):
        ev = {
            "event_id": _sha16(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": "rule:detector",
            "note": note,
            "value": None,
            "fingerprint": fingerprint,
        }
        new_events.append(ev)
        return ev

    for key in claim_order:
        active_obs = active_by_key[key]
        first = active_obs[0]
        fact = first["fact"]
        kind = fact["kind"]
        if kind == "attribute":
            subject = fact.get("attribute")
        elif kind == "relationship":
            subject = fact.get("relation")
        else:
            subject = None

        support = len({i["run_id"] for i in active_obs})
        group = set()
        for sid in {i["source_id"] for i in active_obs}:
            group.update(active_runs_by_source[sid])
        n_runs = len(group)
        seen = [i["started_at"] for i in all_by_key[key]]

        counts = {}
        for i in active_obs:
            counts[i["value"]] = counts.get(i["value"], 0) + 1
        vc_id = discrepancy_id("value_conflict", key)
        if vc_id in resolved_value:
            current_value = resolved_value[vc_id]
        else:
            best = max(counts.values())
            current_value = next(
                cv.value
                for cv in values
                if cv.claim_key == key and counts.get(cv.value, 0) == best
            )

        claims.append(
            Claim(
                claim_key=key,
                kind=kind,
                entity_type=fact["entity_type"],
                entity_name=fact["entity_name"],
                subject=subject,
                target_name=fact.get("target_name"),
                current_value=current_value,
                support=support,
                runs=n_runs,
                first_seen=min(seen),
                last_seen=max(seen),
            )
        )

        found = []
        unstable = n_runs >= 2 and 0 < support < n_runs
        if unstable:
            found.append("unstable")
        if kind == "attribute" and len(counts) >= 2:
            found.append("value_conflict")
        if kind == "relationship" and subject == "supersedes":
            found.append("superseded")
        evidence = first["fact"]["evidence"]
        if (
            not unstable
            and len(active_obs) == 1
            and evidence["confidence"] < 0.7
        ):
            found.append("low_support")

        dvalues = sorted(counts)
        obs_ids = [_get(i["obs"], "observation_id") for i in active_obs]
        source_ids = sorted({i["source_id"] for i in active_obs})
        fingerprint = "|".join(dvalues)
        q = evidence["quote"]
        s = first["source_id"]

        for dkind in found:
            if dkind == "unstable":
                check = (
                    f'Seen in {support} of {n_runs} passes. Re-read "{q}" in {s} '
                    f'and confirm or reject: {fact["entity_type"]} "{fact["entity_name"]}".'
                )
            elif dkind == "value_conflict":
                check = (
                    f'Values differ: {" / ".join(dvalues)}. '
                    "Check the quoted evidence and resolve to one value."
                )
            elif dkind == "superseded":
                check = (
                    f'"{fact["entity_name"]}" replaces "{fact.get("target_name")}". '
                    "Confirm the earlier decision no longer holds."
                )
            else:
                check = (
                    f'One weak sighting (confidence {evidence["confidence"]}). '
                    f'Confirm "{q}" in {s}.'
                )

            did = discrepancy_id(dkind, key)
            detected.add(did)
            last = last_event.get(did)
            if last is None:
                action = "accepted" if dkind == "superseded" else "opened"
                make_event(did, action, fingerprint)
                status = "open" if action == "opened" else "accepted"
            else:
                last_action = _get(last, "action")
                last_fp = _get(last, "fingerprint")
                if last_action == "closed":
                    make_event(did, "reopened", fingerprint)
                    status = "open"
                elif last_action in ("resolved", "accepted"):
                    if last_fp is not None and last_fp != fingerprint:
                        make_event(did, "reopened", fingerprint)
                        status = "open"
                    else:
                        status = last_action
                else:
                    status = "open"
            if new_events and new_events[-1]["discrepancy_id"] == did and new_events[-1][
                "action"
            ] in ("opened", "reopened"):
                opened_at[did] = now

            discrepancies.append(
                Discrepancy(
                    discrepancy_id=did,
                    kind=dkind,
                    claim_key=key,
                    status=status,
                    values=dvalues,
                    observation_ids=obs_ids,
                    source_ids=source_ids,
                    suggested_check=check,
                    opened_at=opened_at.get(did),
                )
            )

    for did, ev in last_event.items():
        if _get(ev, "action") in ("opened", "reopened") and did not in detected:
            make_event(did, "closed", None, note="no longer observed")

    return Detection(
        claims=claims,
        values=values,
        discrepancies=discrepancies,
        new_events=new_events,
    )
