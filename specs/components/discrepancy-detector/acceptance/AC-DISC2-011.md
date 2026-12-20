# AC-DISC2-011

Covers: R-DISC2-005
Kind: generated-test

```gherkin
Given the module discrepancy_detector
When canonical is called with each text below
Then it returns, in order:
  "2000-05" -> "2000-05", "2000-5" -> "2000-05", "may 2000" -> "2000-05", "may. 2000" -> "2000-05", "sept, 2001" -> "2001-09",
  "may 7, 2002" -> "2002-05-07", "may 7 2002" -> "2002-05-07", "7th may 2002" -> "2002-05-07", "7 may, 2002" -> "2002-05-07",
  "2002/5/7" -> "2002-05-07", "1959-08-28" -> "1959-08-28", "dec 1st, 1999" -> "1999-12-01",
  "2002-02-30" -> "2002-02-30", "february 30, 2002" -> "february 30, 2002", "2001-13" -> "2001-13",
  "smarch 2000" -> "smarch 2000", "may 99" -> "may 99",
  "10cm" -> "10 cm", "2.5 cm" -> "2.5 cm", "-3.5%" -> "-3.5 %", "12.5 euro" -> "12.5 euro", "7k" -> "7k",
  "5mm" -> "5mm", "5 mm" -> "5 mm", "2bn" -> "2bn", "3 km" -> "3 km", "3km" -> "3 km",
  "1959" -> "1959", "$40,000" -> "$40,000", "10 cm long" -> "10 cm long", "plastic" -> "plastic", "" -> ""
And MONTHS["january"] is 1, MONTHS["sept"] is 9, MONTHS["dec"] is 12 and MONTHS has 24 keys
```
