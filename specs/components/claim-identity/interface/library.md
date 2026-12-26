# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `claim_identity.py`.

```
assign(ledger, ledger_dir: str, *, repo_root: str = ".") -> ClaimIds
score(x: dict, y: dict, sources: dict[str, str]) -> int
similar(a: str | None, b: str | None) -> bool
tokens(text: str | None) -> set[str]
claim_id(observation_id: str) -> str
name_groups(members: list[list[str]], ledger_dir: str, *, now: str, repo_root: str = ".") -> dict[str, str]
FILE = "claims.jsonl"
GROUP_FILE = "groups.jsonl"
STOP = ("the", "a", "an", "of", "and", "to", "for", "with")
MIN_SCORE = 2
class RegistryError(Exception)
```

`ledger` is a `fact-ledger` `Ledger`; `normalize` is `fact-ledger`'s,
reached through dependency loading with `repo_root`. An observation's
source is its run's `source_id` (`sources` maps each `run_id` to it).
`ClaimIds` is a dataclass (`eq=True`) with fields `ids` (observation id
to claim id, one entry per ledger observation), `keys` (claim id to the
`claim_key` of its first observation in ledger order) and `joins` (the
registry records whose `rule` is `match`, in file order), in that order.

## Matching

`tokens(t)`: the runs of `[a-z0-9]` in `normalize(t)`, as a set,
without the words of `STOP`. `similar(a, b)`: `normalize(a) ==
normalize(b)`, or both token sets are non-empty and their Jaccard
(intersection size over union size) is at least 0.5.

`score(x, y, sources)` compares two observations, giving 0 when any of
these differ: their facts' `kind`, `normalize(entity_type)`, or their
sources. Otherwise:

1. `99` when their `claim_key`s are equal.
2. `0` when the entity names are not `similar`; for a relationship,
   also when the target names are not `similar`; for an attribute, also
   when neither the slot nor the value is the same.
3. Else `1`, plus 1 when their evidence spans overlap, plus 1 when the
   kind is `entity` or the slot is the same, plus 1 when the value is
   the same.

The slot is `normalize` of the fact's `attribute`, or else its
`relation`. A value is `None` for a `None` value, else
`normalize(str(value))` with booleans as `true`/`false`; values are the
same when both are not `None` and equal. Spans overlap when both
evidence `source_id`s are equal, `location`'s `start` and `end` are
numbers on both, and each `start` is less than the other's `end`.

## Assigning

`assign` reads the registry, then considers the ledger observations not
registered yet (pending), in ledger order, grouped by `run_id` in order
of each run's first pending observation. Within a run, its pending
observations are grouped by `claim_key` (a *key group*, in order of
first observation). For each run in turn:

- A key group and an ID are candidates when the ID has no observation
  from this run (one to one: two claims of one run never share an ID)
  and the best `score` of any observation of the group against any
  observation of the ID (registered before this run) is at least
  `MIN_SCORE`.
- Candidates are taken by best score, highest first, then by key group
  order, then by the ID's first observation's position in the ledger;
  a pair is kept when neither its key group nor its ID was kept already.
- A kept key group joins its ID; every other key group starts a new ID,
  `claim_id(<its first observation id>)`: the first 16 lowercase hex
  characters of the SHA-256 of `"claim|" + observation_id`.

Each observation of the run then gets one record, in ledger order:
`{"observation_id", "claim_id", "claim_key", "rule", "matched"}`, where
`rule` is `new` for a group that started an ID, `key` for a join whose
best score was 99, else `match`; `matched` is, for a join, the id of
the ID's observation that gave the best score (the first in ledger
order among ties), else `null`. Registry records for observation ids
that are not in the ledger are ignored.

## Registry

`<ledger_dir>/claims.jsonl` is UTF-8 JSON Lines, one record per line as
`json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"`.
`assign` appends all of its new records in one write, then flushes and
`os.fsync`s the file; with none it does not touch the file, and a
missing file counts as empty and is created only when there are
records. It never rewrites a line.

When the file's last line has no `\n` at its end, or is not a JSON
object holding the five fields (a build killed while writing), the file
is truncated to the end of the line before it, and that line's
observation is pending again. Any other line that is blank or is not
such a JSON object raises `RegistryError` with the message `cannot read
<path> line <n>: not a claim record; restore it from a backup or remove
the file to number the claims afresh`, `<n>` 1-based, and the file is
left unchanged. Two records for one observation id also raise
`RegistryError` (`... line <n>: observation <id> is registered twice`).

## Group names

A claim can hold several IDs: claim matching joins claims named
differently, and the same claim in two sources has two IDs. Its durable
name is a *group name*, one of its IDs, which corrections, history and
answers use.

`name_groups(members, ledger_dir, now=now)` takes this build's
partition: lists of claim IDs that are one claim now, each ID in at most
one list (a list may have one ID). It returns a dict from every ID in
`members` to its group name.

- An ID's *age* is the position of its first record in `FILE`; an ID
  not in `FILE` raises `RegistryError` (`... claim <id> is not
  registered`). Older means a smaller position.
- An ID's *current name* is the `group` of its last record in
  `GROUP_FILE`, else the ID itself.
- The lists are taken in order of their oldest member. A list's
  candidates are its members and their current names. Its name is the
  oldest candidate that no earlier list has taken. An earlier list's
  oldest member is older than this list's, and it can always take a
  candidate at least that old, so this list's oldest member is never
  taken and a name is always found.
- An ID in two lists raises `ValueError` (`claim <id> is in two
  groups`), before anything is written.

So two claims that join take the older one's name; when they part
again, the part holding that ID keeps it, and the other part gets its
own old name back. A name whose ID is no longer observed (its source
removed or erased) is still a candidate through the current names, so
the group keeps it. With no `GROUP_FILE`, every ID's current name is
itself.

For each ID in `members` whose name differs from its current name, one
record `{"claim_id", "group", "at"}` (`at` is `now`) is appended to
`<ledger_dir>/GROUP_FILE`, in the order of `members`, in one write,
then flushed and `os.fsync`ed; with none the file is not touched, and a
missing file is created only when there are records. It is UTF-8 JSON
Lines written like `FILE`, never rewritten, and read like it: a cut-off
last line is removed; any other bad line raises `RegistryError` with
`cannot read <path> line <n>: not a group record; restore it from a
backup or remove the file to name the groups afresh`. A record holds only
claim IDs (hex) and a time, so nothing a source says can be read from it.
