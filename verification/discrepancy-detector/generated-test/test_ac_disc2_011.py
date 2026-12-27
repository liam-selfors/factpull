# hotdocs-criterion: sha256:b3a710e1ab351804fae2e77a5beeb1d9980cc0f7d81fe44e725d23aeb3e00fd3
# AC-DISC2-011 (Covers: R-DISC2-005)
# canonical rewrites dates, grouped numbers and numbers with units into one
# spelling; MONTHS maps month words to month numbers.

import discrepancy_detector


CASES = [
    ("2000-05", "2000-05"),
    ("2000-5", "2000-05"),
    ("may 2000", "2000-05"),
    ("may. 2000", "2000-05"),
    ("sept, 2001", "2001-09"),
    ("may 7, 2002", "2002-05-07"),
    ("may 7 2002", "2002-05-07"),
    ("7th may 2002", "2002-05-07"),
    ("7 may, 2002", "2002-05-07"),
    ("2002/5/7", "2002-05-07"),
    ("1959-08-28", "1959-08-28"),
    ("dec 1st, 1999", "1999-12-01"),
    ("2002-02-30", "2002-02-30"),
    ("february 30, 2002", "february 30, 2002"),
    ("2001-13", "2001-13"),
    ("smarch 2000", "smarch 2000"),
    ("may 99", "may 99"),
    ("10cm", "10 cm"),
    ("2.5 cm", "2.5 cm"),
    ("-3.5%", "-3.5 %"),
    ("12.5 euro", "12.5 euro"),
    ("7k", "7k"),
    ("5mm", "5mm"),
    ("5 mm", "5 mm"),
    ("2bn", "2bn"),
    ("3 km", "3 km"),
    ("3km", "3 km"),
    ("1959", "1959"),
    ("$40,000", "$40000"),
    ("10 cm long", "10 cm long"),
    ("plastic", "plastic"),
    ("", ""),
    ("1,000", "1000"),
    ("-12,345.50", "-12345.50"),
    ("1,234,567", "1234567"),
    ("1,000 users", "1000 users"),
    ("1,000users", "1000 users"),
    ("\u20ac1,000", "\u20ac1000"),
    ("\u00a312,000.5", "\u00a312000.5"),
    ("$1000", "$1000"),
    ("1000.00", "1000.00"),
    ("0,123", "0,123"),
    ("1,00", "1,00"),
    ("12,34", "12,34"),
    ("1,0000", "1,0000"),
    ("1.000", "1.000"),
    ("1 000", "1 000"),
    ("100,200,3", "100,200,3"),
    ("1,000k", "1,000k"),
    ("10k", "10k"),
    ("$$1,000", "$$1,000"),
    ("1,000 ", "1,000 "),
]


def test_canonical_returns_expected_spellings_in_order():
    inputs = [text for text, _ in CASES]
    expected = [result for _, result in CASES]
    actual = [discrepancy_detector.canonical(text) for text in inputs]
    mismatches = [
        (text, want, got)
        for text, want, got in zip(inputs, expected, actual)
        if want != got
    ]
    assert mismatches == [], mismatches
    assert actual == expected


def test_months_mapping():
    months = discrepancy_detector.MONTHS
    assert months["january"] == 1
    assert months["sept"] == 9
    assert months["dec"] == 12
    assert len(months) == 24