# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `discrepancy_detector.py`.

```
detect(ledger, current: dict[str, str], *, now: str, contradictions: list = (), cross_source: list = (),
       judgments: dict | None = None, said: dict | None = None, names: dict | None = None,
       closing_notes: dict | None = None, disputes: list = (), repo_root: str = ".") -> Detection
VALUE_KINDS = ("value_conflict", "superseded", "low_support")
discrepancy_id(kind: str, claim_key: str) -> str
active_runs(runs: list[dict], current: dict[str, str]) -> set[str]
canonical(text: str) -> str
MONTHS: dict[str, int]
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source",
         "correction_conflict")
```

`ledger` is a `fact-ledger` `Ledger`; `normalize` and `claim_key` are
`fact-ledger`'s, reached through dependency loading with `repo_root`. An observation's `fact` is a dict in the `fp-records` `to_dict` form;
its `evidence` is `{"source_id", "location", "quote", "confidence"}`,
of which the detector reads only `quote`, `confidence` and `location`'s
`start` (a `location` or `start` that is absent or `null` counts as
`-1`). An
observation's source id is its run's `source_id`. `current` maps each source id now in the
workspace to its content hash. `now` is a UTC time `YYYY-MM-DDTHH:MM:SSZ`.
`Detection`, `Claim`, `ClaimValue`, `Discrepancy` are dataclasses
(`eq=True`) with these fields, in order:

- `Detection`: `claims`, `values`, `discrepancies`, `new_events` (lists).
- `Claim`: `claim_key`, `kind`, `entity_type`, `entity_name`, `subject`
  (the attribute or relation, else `None`), `target_name`,
  `current_value`, `support`, `runs`, `first_seen`, `last_seen`,
  `entered` (the number of its active observations that a person entered,
  those holding `entered_by`; default 0).
- `ClaimValue`: `claim_key`, `value`, `observations`, `first_seen`,
  `last_seen`.
- `Discrepancy`: `discrepancy_id`, `kind`, `claim_key`, `status`,
  `values`, `observation_ids`, `source_ids`, `suggested_check`,
  `opened_at`.

## Active observations

A run is active when `current[run.source_id] == run.content_hash` and
its `(model, prompt_version)` equals that of the active-hash run of the
same source with the latest `started_at` (ties: later in the ledger),
leaving runs of `kind` `correction` out of that choice; a run of `kind`
`correction` is active when its `content_hash` equals
`current[run.source_id]`.
An observation is active when its run is active. `active_runs(runs,
current)` is the set of `run_id`s of the active ones of `runs`. An observation's
subject entity claim key is its `entity_key` when it has one (as
`claim-matcher` adds), else `claim_key` of the entity fact
`{"kind": "entity", "entity_type": <its entity_type>, "entity_name":
<its entity_name>}`; its target entity claim key, for a relationship,
is its `target_key` when it has one, else `claim_key` of the entity
fact for its `target_type` and `target_name`. A claim's subject and
target entities are those of its first active observation. A claim's group runs
are the active runs of the source(s) of its active observations, leaving
out runs whose `kind` is `correction` (a fact a person entered is not a
pass of the source). Such a run still counts in the `support` of its own
claim, and `entered` says how many of those a person entered.

## Said times

`said` (`None` counts as `{}`) maps a source id to a dict from message
id to `[time, precision]` or `[time, precision, speaker]`: `time` a UTC
time `YYYY-MM-DDTHH:MM:SSZ`, `precision` one of `time`, `day`, `month`,
`year`, and `speaker` a string naming who made the statement, or
`None`. An observation's said time is `said[<its source id>][<its
message_id>]` when both keys are present, else it has none (it is
*undated*). Its *speaker* is that entry's third element when it has
one that is a non-empty string, else it has none. Speakers are
compared as strings; a caller that knows two names are one person
passes one string for both. `names` (`None` counts as `{}`) maps a
speaker to the name to show for it; a speaker's *label* is
`names[speaker]` when present, else the speaker itself, and an
observation with no speaker is labelled by its source id. A said time is
*impossible* when its time is later than `now` plus one day, or earlier
than `1990-01-01T00:00:00Z`; an impossible said time counts as none,
and the observation is also *impossibly dated*.

Two said times are *the same time* when they are equal at the coarser
of their two precisions: for `time`, the same `YYYY-MM-DDTHH:MM`; for
`day`, the same `YYYY-MM-DD`; for `month`, the same `YYYY-MM`; for
`year`, the same `YYYY`. One said time is *later* than another when it
is not the same time and its `time` is greater (the strings compare in
time order). A said time's *date* is its `time`'s first 10 characters
for `time` and `day`, its first 7 for `month` and its first 4 for
`year`.

An observation of an attribute is *marked past* when, in its evidence
quote, one of the phrases `used to`, `previously`, `originally`,
`formerly`, `no longer`, `instead of` is followed, after at most three
other words, by an occurrence of its value, and none of those words
contains a digit or is `now`, `to` or `is`. Words are runs of
characters other than whitespace, with leading and trailing characters
that are neither letters nor digits removed (so `1,000,` is the word
`1,000`), compared casefolded. A phrase matches consecutive words. An
occurrence of the value is a run of consecutive words whose
concatenation, with `,` removed, equals the value casefolded with
spaces and `,` removed (so `1,000` matches `1000`, and `10 cm` the
words `10` `cm`). When the value has no occurrence after such a
phrase, the observation is not marked past (so `1k` never matches
`1000`). A marked-past
observation counts as undated.

## Claims and values

One `Claim` per `claim_key` of an active observation, in order of first
active observation: `kind`, `entity_type`, `entity_name` (first
spelling), `subject`, `target_name` from that observation's fact;
`support` the number of distinct active runs that observed it; `runs` the
number of its group runs; `first_seen`/`last_seen` the earliest and
latest `started_at` of the runs of all its observations, active or not.
A value is `canonical(normalize(str(value)))` for an attribute
(booleans as `true`/`false`) and `"true"` otherwise. `values` has one `ClaimValue`
per (claim, value) over all observations of the claimed keys, active or
not, in order of first observation, counting observations, with
`first_seen`/`last_seen` the earliest and latest `started_at` of those
observations' runs. The
`current_value` is, in order:

1. for an attribute claim, the `value` of its *resolution*: the
   latest `resolved` event, in ledger order, with a `value` that is not
   `None`, among the events of the ids `discrepancy_id(kind,
   claim_key)` for each `kind` in `VALUE_KINDS` whose last event is
   `resolved`, or that is the claim's `value_conflict` while it is
   detected because it is reopened by a newer statement (its first
   event may then be `opened`). It holds whether or not that kind is
   detected for the claim now;
2. otherwise, including after another reopening, when `judgments` holds
   the claim key with verdict `same` and a `value` that is not `None`,
   `canonical(normalize(value))`;
3. otherwise the claim's *newest value* (below) when it has one;
4. otherwise the source value (below) given by most of the claim's
   group runs, ties going to the smallest value (Python string order),
   so the choice does not depend on the order observations were
   recorded in.

## Retired entities and standing values

An entity claim key is retired when it is the target entity claim key
of an active observation of a relationship claim whose subject is
`supersedes`: a later decision in its source replaced it.

A claim's standing values: each active run with an active observation
of the claim whose subject entity claim key is not retired gives one,
the value of that run's such observation said last. When no run gives
one (every observation's subject is retired), each active run with an
active observation of the claim gives the value of its observation said
last instead. *Said last* is the observation with the latest said time
(dated observations after undated ones); among those at the same time,
or all undated, the one with the largest evidence `start`; ties going
to the one later in the ledger.

A claim's *source values*: for each source of its group runs, the
standing value given by most of that source's active runs that give
one (ties: the smallest); the source value's *time* is the latest said
time among the active observations of that source with that value,
or none when all of them are undated. The *dated* source values are
those with a time. The claim's *newest value*, when it has dated
source values, is the value of the latest of them; when several dated
source values at the same time as the latest give different values,
it is the one given by most runs among those, ties going to the
smallest.

## Canonical values

`canonical(text)` rewrites a whole value that is a date, a grouped
number, or a number with a unit into one spelling, so equal values
written differently compare equal; it is for comparison only, and shown
values keep the source's spelling. `text` is already normalized. A
*grouped number* matches `-?[1-9]\d{0,2}(,\d{3})+(\.\d+)?`; written
*plainly*, its commas are removed.
`MONTHS` maps `january` to `december` to 1 to 12, and also `jan`,
`feb`, `mar`, `apr`, `jun`, `jul`, `aug`, `sep`, `sept`, `oct`, `nov`
and `dec`. A month word may end with `.`; a day may end with `st`,
`nd`, `rd` or `th`; a year has exactly four digits. In order, the first
form the whole text matches gives the result:

1. `YYYY-M-D` or `YYYY/M/D` (month and day of one or two digits):
   `YYYY-MM-DD`.
2. `YYYY-M`: `YYYY-MM`.
3. `<month> <day>, <year>`, `<month> <day> <year>`, `<day> <month>
   <year>` or `<day> <month>, <year>`: `YYYY-MM-DD`.
4. `<month> <year>` or `<month>, <year>`: `YYYY-MM`.
5. A number (digits, optionally a `-` before and a `.` and digits
   after, or a grouped number) followed, with or without one space, by
   a unit of letters or `%` that is not a multiplier (`k`, `m`, `mm`,
   `b`, `bn`, `mn`, which in business text can mean thousands, millions
   or billions and are kept as written): `<number> <unit>`, the number
   written plainly.
6. A grouped number, optionally after one `$`, `€` or `£`: the sign,
   then the number written plainly (`$1,000` gives `$1000`).

Months and days are written with two digits. A date form whose month
or day is not a real calendar date (`datetime.date` refuses it) is not
a match, and the next form is tried. Text that matches no form is
returned unchanged.

## Dropped claims

A source of `current` that has active runs may have a previous version:
among its runs whose `content_hash` differs from `current[source]`, the
one with the latest `started_at` (ties: later in the ledger) names it;
the previous runs are the runs with that content hash and that run's
`(model, prompt_version)`. A claim key that every previous run of a
source observed, and that no active observation has, is a dropped
claim. Dropped claims follow the other claims, in order of first
previous observation. Each is a `Claim` with its fields from that
observation's fact, `support` 0, `runs` the number of active runs of
the source, `first_seen`/`last_seen` as for other claims, and
`current_value` the value with most previous observations (ties: the
smallest).

## Discrepancies

In claim order, each claim that is not dropped gives, in this order:

- `unstable` when its group runs are at least 2 and `0 < support <
  runs` (the unstable condition), unless it is an attribute or
  relationship claim whose subject entity, or (for a relationship) whose
  target entity, has an entity claim that meets the unstable condition:
  such a claim only echoes its entity's instability.
- `value_conflict` when it is an attribute claim and any of these
  holds, unless `judgments` (a `claim-matcher`
  `judge_values` result; `None` counts as `{}`) holds its claim key with
  verdict `same` or `different`: the values say the same thing in other
  words, or are not values of one property, so they do not conflict:
  - one source's active runs give at least two distinct standing
    values;
  - it has dated source values, and two of them at the same time as
    the newest value's differ;
  - it has dated source values and an undated source value (from an
    undated, impossibly dated or marked-past observation's source) that
    differs from the newest value;
  - it has dated source values, and a *rival statement*: an active
    observation that is dated, not marked past, and whose subject
    entity claim key is not retired, whose value differs from the
    newest value, and that has no speaker or a speaker that is not the
    speaker of any dated active observation with the newest value. A
    later statement shows a change only when the same speaker made the
    earlier one; otherwise either may be wrong, or they may be about
    different things;
  - it has no dated source values and at least two distinct source
    values;
  - it is reopened by a newer statement (see "Status and audit
    events").
- `superseded` when it is a relationship claim with subject
  `supersedes`, or an attribute claim that is not a `value_conflict`
  and has at least two distinct values among its active observations
  (the value changed later in a source, or was changed by the same
  speaker from one time to a later one, or belonged to a replaced
  decision).
- `low_support` when it does not meet the unstable condition, has exactly one active
  observation, and that observation's confidence is below `0.7`.

Each dropped claim gives `dropped`, unless it is an attribute or
relationship claim whose subject or target entity has a dropped entity
claim. For `dropped`, `values` are the distinct values of its previous
observations, sorted, `observation_ids` those observations' ids in
ledger order, `source_ids` their sorted distinct source ids, and `<q>`
and `<s>` below come from the first of them.

Then the pairs of `contradictions`, each a pair of claim keys `[a, b]`,
are filtered. A pair is valid when both are claims of this detection
and they differ. A valid pair is dropped when one side's claim has an
active observation whose subject entity claim key is the other side's
subject entity claim key (matching already made them one claim, and any
disagreement shows as a `value_conflict`), and when either side's
subject entity claim key is retired. The rest are grouped by the
unordered pair of their two subject entity claim keys; each group keeps
one pair: the one with the most `attribute` sides, ties going to the
one given first, and a pair given before in either order counts once.
Each kept pair, in the order given, gives one `contradiction`: with `first` and `second` the two in claim order,
`claim_key` is `first`, `discrepancy_id` is
`discrepancy_id("contradiction", first + "||" + second)`, `values` are
the two claims' labels, sorted, `observation_ids` both claims' active
observations' ids in ledger order, and `source_ids` their sorted
distinct sources. A claim's label is `<entity_type> "<entity_name>"`,
followed for an attribute by `: <subject> = <current_value>` and for a
relationship by ` <subject> "<target_name>"`.

Last, each finding of `cross_source` (a `cross-checker` finding dict
`{"claim_key", "source_id", "entity", "row", "column", "value",
"confidence"}`), in order, whose `claim_key` is a claim of this
detection, gives one `cross_source` discrepancy, skipping one whose id
was already given, and skipping an `entity` claim's finding when an
`attribute` claim with the same subject entity claim key has a finding
for the same `source_id`, `entity` and `row` (the attribute says the
same with its value): `claim_key` its claim key, `discrepancy_id`
`discrepancy_id("cross_source", claim_key + "||" + source_id + "#" +
entity + ":" + str(row))`, `values` the sorted pair of the claim's
label and `<entity> row <row>: <column> = <value>`, `observation_ids`
the claim's active observations' ids in ledger order, and `source_ids`
the sorted distinct sources of those observations and the finding's
`source_id`.

After those, each entry of `disputes` whose `claim_key` is a claim of
this detection gives one `correction_conflict` discrepancy: two people corrected one statement differently, and the
later does not win. An entry is `{"claim_key", "source_id",
"corrections"}`, `corrections` a list of `{"correction_id", "actor",
"at", "note", "value"}` in order (`value` `None` for not a fact):
`claim_key` its claim key, `discrepancy_id`
`discrepancy_id("correction_conflict", claim_key + "||" + "|".join(<the
correction ids>))`, `values` the sorted distinct values (`not a fact` for
`None`), `observation_ids` the claim's active observations of that
source in ledger order, `source_ids` `[source_id]`, and suggested check
`<actor> corrected this to <value> on <date of at> (<note>); ...`, one
part per correction in order joined by `; `, then `. Settle it: withdraw
one with factpull correct --withdraw ID.`, with `not a fact` for a value
of `None` and ` (<note>)` left out when the note is `None`. Its events
follow the rules below like any other kind.

`discrepancy_id(kind, claim_key)` is the first 16 hex characters of
the SHA-256 of `kind + "|" + claim_key`. `values` are the distinct
active values, sorted; `observation_ids` the active observations' ids in
ledger order; `source_ids` their sorted distinct source ids. The
fingerprint is `"|".join(values)`, except for a value_conflict reopened by a newer statement (see "Status and audit events"). `suggested_check`, with `<q>` the
first active observation's quote and `<s>` its source id:

- `unstable`: `Seen in <support> of <runs> passes. Re-read "<q>" in <s> and confirm or reject: <entity_type> "<entity_name>".`
- `value_conflict`: `Values differ: <values joined by " / ">. Check the quoted evidence and resolve to one value.`,
  followed, for each undated source value's source in sorted order
  whose observations with that value include an impossibly dated one,
  by ` (<source> has an impossible date <time>)` with the earliest such
  observation's `time`, and else, for each other source of an undated
  source value that differs from the newest value, by ` (<source> gives
  it as a past figure)` when that source's observations with that value
  are all dated and marked past, else by ` (<source> has no date)`. When the claim has a rival statement and is not reopened
  by a newer statement, it is instead
  `Different speakers give different values: <entries>. Showing the
  newest. It may have changed, one may be wrong, or they may be about
  different things.`, where `<entries>` lists each distinct value of
  the claim's dated, not marked past active observations whose subject
  entity claim key is not retired, as `<value> (<source>, <date>)` with
  the source and said time's date of its observation said last (ties:
  the smallest source id), from the latest to the earliest (ties: the
  smallest value first), joined by ` and `. When the claim is reopened
  by a newer statement it is
  instead `You resolved this to <the resolution's value> on <date of
  the resolution's at>. A newer statement on <its said time's date>
  says <its value>.`, with the latest such statement (ties: the one
  later in the ledger).
- `superseded`: for a relationship, `"<entity_name>" replaces "<target_name>". Confirm the earlier decision no longer holds.`;
  for an attribute, `<subject> was given as <current_value>, after <the other values joined by " / ">. Confirm the earlier value no longer holds.`;
  when the claim's dated, not marked past active observations whose
  subject entity claim key is not retired give at least two distinct
  values, it is instead `<label> gave <value> on <date>, after <value>
  on <date>, .... Confirm the earlier value no longer holds.`: first
  the newest value, then the other values of those observations from
  the latest to the earliest (ties: smallest value first), each with
  the said time's date of its observation said last, the others joined
  by `, `; `<label>` is the label of the newest value's observation said
  last.
- `low_support`: `One weak sighting (confidence <c>). Confirm "<q>" in <s>.`, with `<c>` the observation's confidence written with `str` (`0.6`).
- `dropped`: `Seen in every pass of the previous version of <s> but in none of the current one. Check whether "<q>" was removed or missed.`
- `contradiction`: `These claims disagree: <first's label> / <second's label>. Check which one holds now.`
- `cross_source`: `The conversations say <label>; <table source> row <row> has <column> = "<value>". Check which is right and correct the other.`, with `<table source>` the finding's `source_id`.

## Status and audit events

The last ledger event of a discrepancy id decides its state. Each
detected discrepancy:

- with no event: a new event `opened` (for `superseded`, `accepted`)
  with actor `rule:detector`; status `open` (`accepted`).
- whose last event is `closed`: a new `reopened` event; status `open`.
- whose last event is `resolved` or `accepted` with a fingerprint that
  is not `null` and differs from the current one: a new `reopened`
  event; status `open`. Otherwise the status is that action. A saved
  fingerprint also matches when `canonical` of each of its `|` parts
  (a last part starting `after ` kept as is, last), the others' distinct
  results sorted, joined by `|` gives the current one.
- otherwise: status `open`, no new event.

An attribute claim's `value_conflict` is *reopened by a newer
statement* when the claim has a resolution (see "Claims and values"),
whichever item it was resolved on, and an active observation whose
run's `started_at` is later than the resolution's `at`, whose said time is later
than the said time of every dated observation of the claim whose
run's `started_at` is not later than that `at` (any said time counts
when none of them is dated; an undated observation never reopens), and
whose value differs from `canonical(normalize(<the resolution's value>))`. It is then detected,
with the fingerprint `"|".join(values) + "|after " + <that
observation's observation_id>` (the latest such observation, ties: the
one later in the ledger), so it gets a `reopened` event as above; while its status is `open` the claim's
`current_value` stays the resolution's value.

`opened_at` is the `at` of its latest `opened` or `reopened` event (a
new one included). A discrepancy id whose last event is `opened` or
`reopened` and that is not detected now gets a `closed` event, note
`no longer observed`, or, when `closing_notes` (`None` counts as `{}`)
holds its `claim_key`, or else `claim_key(<fact>)` of an observation
whose claim key is its `claim_key`, that note (such as `source corrected: <id>`): a
correction made it go, and the record says so. New events have `at` `now`, the current
fingerprint (for `closed`, `null`), `note` and `value` `null` unless
stated, and `event_id` the first 16 hex characters of the SHA-256 of
`discrepancy_id + "|" + action + "|" + now`; they are returned in the
order made, closings last.
