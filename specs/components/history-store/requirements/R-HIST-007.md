# R-HIST-007

**R-HIST-007** — `parse_as_of` and `open_as_of` MUST behave as the interface states: a bare date is the end of that day, a moment before history starts is refused, the connection shows only the tracked tables as of the moment, and gaps give warnings.
