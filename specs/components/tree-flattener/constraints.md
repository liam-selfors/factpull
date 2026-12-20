# Tree Flattener — Non-Functional Constraints

- **Standard library only.**
- **Pure.** `flatten` reads only its arguments and does not change the
  tree it is given.
- **Scale.** Flattening a tree of 200,000 records with one nested list
  each completes in under 20 seconds.
