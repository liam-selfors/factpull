Mutants the tests are not expected to kill, because they don't change what `assign` returns:
the dependency-loading reuse check; the fast path that treats equal names as similar (the
Jaccard test gives the same answer); keeping the earliest position when observations already
arrive in position order; and widening the candidate prefilter, which only makes matching
slower. Narrowing the prefilter does change results; AC-CID-007's names at Jaccard 0.5
catch it.
