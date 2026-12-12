# Table samples

Small, **synthetic** tables that overlap the conversation samples in
`examples/conversations/`. They exist to test matching people and
companies across sources and checking conversation facts against tables.
They are not real records.

| File | What it is | Expected checks |
| --- | --- | --- |
| `enron-people.csv` | A people directory for the Enron sample: the names and `@enron.com` addresses of people who appear in `enron-brazil.mbox`, in the "Last, First" form the mail headers use. The `jeff.ader` and `george.wood` addresses are made up in the same pattern. | Each row should join the same person seen as an email participant or named in a fact ("Jeff Ader", "George Wood (Woody)"). |
| `enron-originations.csv` | The "Originations Schedule" as the July 2001 emails describe it before John Llodra's correction: the Central Maine Power deal ($5 MM) and the NEPOOL ICAP sale ($40,000) both under Jeff Ader. | The emails say the Central Maine Power value belongs to John Llodra and George Wood, so a `cross_source` discrepancy should name row 1. |
| `ami-design-spec.csv` | A design sheet for the AMI remote control that says the case is rubber. | The meeting says the case is plastic ("Plastic.", "mostly plastic"), so a `cross_source` discrepancy should name row 1. |
