Mutants the tests are not expected to kill, because they don't change what `assign` returns:
the dependency-loading reuse check; the fast path that treats equal names as similar (the
Jaccard test gives the same answer); keeping the earliest position when observations already
arrive in position order; widening the candidate prefilter (a lower start of its word-count range, or a smaller
number of shared words needed), which only makes matching slower; and the entity bonus
written as "kind is entity", which equals "same slot" for entities, whose slots are both
empty. Narrowing the prefilter does change results; AC-CID-007's names at Jaccard 0.5
catch it.
