# Log samples

Both files are synthetic, written for Factpull's examples, and released
with the repository under Apache-2.0. They reuse the deals from
`examples/trees/enron-deals.json`:

- `deal-desk.log`: an application log in timestamped levelled lines,
  with a Python traceback joined to the error entry above it.
- `portal-access.log`: a web server access log in combined format, with
  `-` for missing user and size.
