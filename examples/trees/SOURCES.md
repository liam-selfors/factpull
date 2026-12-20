# Semi-structured samples

Both files are synthetic, written for Factpull's examples, and released
with the repository under Apache-2.0. They reuse names and values from
the other samples so tree tables join with them:

- `enron-deals.json`: two deals from `examples/tables/enron-originations.csv`
  as a nested CRM export, with counterparty objects, contact lists (a
  single contact object on the second deal) and tag lists.
- `ami-parts.xml`: the AMI remote control's parts from
  `examples/tables/ami-design-spec.csv` as XML, with attributes and a
  repeated `supplier` element on one part only.
