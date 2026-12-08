# R-DISC-004

**R-DISC-004** — `compare(sources, state_path)` MUST classify each source as `new` when its id is not in the state file, `changed` when its content hash differs from the recorded one, and `unchanged` otherwise, and list as `removed` each recorded id with no matching source; when `state_path` does not exist every source is `new`. `save_state` MUST write the state file in the interface's format so that `compare` of the same sources afterwards reports all of them `unchanged`.
