# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `claim_linker.py`.

```
link(ledger, records: list[dict], *, repo_root: str = ".") -> Linked
class Linked
```

`ledger` is a `fact-ledger` `Ledger` as `claim-matcher` `canonicalize`
returns it: each observation is a dict with at least `observation_id`,
`run_id`, `claim_key`, `raw_claim_key` (its key before matching, one per
claim ID), `fact` and, unless a person entered it, `claim_id`. `records`
are all the records of `correction-ledger` `read`; those whose target's
`kind` is not `link` are ignored. `in_force` and `status_row` are
`correction-ledger`'s, `discrepancy_id` and `KINDS` are
`discrepancy-detector`'s, reached through dependency loading with
`repo_root`.

`Linked` is a dataclass with `observations` (the ledger's, in order;
those whose key changes are copies with another `claim_key`),
`statuses`, `notes`, `disputes`, and one method, `keep` (below).

## Facts

Only observations of kind `attribute` take part; all others are returned
as they are. Before any decision, two observations are of one *fact* when
they have the same `claim_key`, or the same `claim_id` (not `None`), or
through others.

A decision's target names two claim IDs. Its *a* is the one whose first
observation comes first in the ledger, its *b* the other. A decision in
force of which one ID has no observation is `not_applied` with reason
`fact_gone`, and takes no further part.

## Applying decisions

Over the decisions in force, in order of first record:

1. **Separate.** For each distinct pair (*a*, *b*) of the `different`
   decisions, in order: when *a*'s and *b*'s observations are in one fact
   or part, it is divided into two *parts*. *a*'s observations go to
   *a*'s part and *b*'s to *b*'s. The readings of one sentence move
   together: another observation whose run's `source_id` and
   `message_id` (and evidence `quote`, when `message_id` is `None`) are
   those of an observation of *b* and of none of *a* goes to *b*'s part,
   and one that shares them with *a* only goes to *a*'s (another pass
   read the sentence with another type or wording). Any other one, also
   one sharing its message with both (one sentence that names two
   things), goes to *b*'s part when its `raw_claim_key` is that of *b*'s
   observations and not that of *a*'s (it is worded as *b* is), else to
   *a*'s. Whether or not they were in
   one, *a*'s part is then marked with *b*, and *b*'s with *a*; a part
   divided later leaves its marks to both halves.
2. **Join.** Each `same` decision unites the facts or parts of its *a* and
   its *b*, also through other decisions.
3. **Dispute.** When a `different` decision's *a* and *b* are now in one
   joined fact, it and every `same` decision of that fact contradict each
   other: all are *disputed*, none applies, and steps 1 to 3 start again
   without them, until no such decision is left.

Every decision left is `applied`. Two decisions by different people with
the same verb and IDs count as one here, and both are `applied`.

The new claim keys, with `|not:<ID>` appended for each distinct ID a fact
is marked with, sorted:

- an observation of a joined fact: `same|<the distinct IDs named by the
  same decisions of that fact, sorted, joined by "|">`, then the marks of
  all its parts. So a joined fact is one claim, whatever its parts were
  called, and its key does not depend on wordings, on who decided or on
  which sources remain;
- else, an observation of a marked part: its `claim_key`, then the marks;
- else its `claim_key` is unchanged.

A joined or separated fact's key is its own, so its discrepancies and what
a person decides about them are its own too. They come back when the same
decision is made again, and never touch the facts it was made from.

## Statuses, disputes and notes

`statuses` is one `status_row(<its last corrected record>, status,
reason)` per decision, in order of first record: the status above, or
`withdrawn` when its last record is; `reason` is `None` unless stated.

`disputes` has one entry per joined fact found in step 3, in the order
found (within a round, by the first observation of the earliest *a*):
`{"claim_key", "source_id", "corrections"}` in the form
`discrepancy-detector` takes, `corrections` one `{"correction_id",
"actor", "at", "note", "value"}` per decision disputed with it, in order
of first record, `value` `one fact` for `same` and `different facts` for
`different`; `claim_key` the final key, and `source_id` the run's, of the
first observation of the first of those decisions' *a*.

`notes` maps claim keys to closing notes, so a discrepancy that a decision
made go says so:

- for each input `claim_key` whose observations' key changed and for which
  the ledger's last event of `discrepancy_id(kind, <it>)` is `opened` or
  `reopened` for some `kind` of `KINDS`: `one fact: <correction_id>` with
  the first `same` decision of the joined fact, else `different facts:
  <correction_id>` with the first `different` decision that marked the
  part;
- for each withdrawn decision, `withdrawn: <correction_id>` for each
  key its IDs' observations had while it applied, unless that key has a
  note already. Those keys are worked out, not remembered: `link` is run
  again (without notes) with the records before the decision's last
  `withdrawn` record and that record left out, and the keys of the
  decision's *a*'s and *b*'s observations in it are taken, so a fact
  joined by several decisions, or a part with several marks, is found
  by its whole key. A discrepancy under a key not found so closes with
  the detector's general reason, never a wrong one.

## Contradictions and judgments

`keep(pairs, judgments)` returns `(pairs, judgments)` as new objects:
`pairs` (`claim-matcher` contradictions, lists of two claim keys) without
those whose two keys are, in either order, a key of *a*'s fact and a key
of *b*'s of one applied `different` decision; `judgments` (claim key to
`{"verdict", "value"}`) without those whose verdict is `different` and
whose key is a joined fact's. A person has already said that these are two
facts, or one, and the model does not get to hide the disagreement.
