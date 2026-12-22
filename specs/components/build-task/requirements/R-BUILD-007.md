# R-BUILD-007

**R-BUILD-007** — For `postgres`, when dmt refuses the plan with `E501` refusals on the model's own tables, `main` MUST empty Factpull's tables, plan once more and go on, as the interface's step 7r states (D4), removing `build.json` first, saying so on stdout, and never planning a third time; any other failed `plan` empties nothing.
