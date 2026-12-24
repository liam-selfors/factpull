# hotdocs-criterion: sha256:bc12cbe96b3798c1f03077efe412cf13dea9f14f039530567c26f83116f694c6
"""AC-DISC2-011: canonical rewrites dates and numbers with units into one spelling.

Covers: R-DISC2-005
"""

import pytest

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
    ("$40,000", "$40,000"),
    ("10 cm long", "10 cm long"),
    ("plastic", "plastic"),
    ("", ""),
]


@pytest.mark.parametrize("text,expected", CASES, ids=[repr(c[0]) for c in CASES])
def test_canonical_each_text(text, expected):
    assert discrepancy_detector.canonical(text) == expected


def test_canonical_all_in_order():
    results = [discrepancy_detector.canonical(text) for text, _ in CASES]
    assert results == [expected for _, expected in CASES]


def test_months_table():
    months = discrepancy_detector.MONTHS
    assert months["january"] == 1
    assert months["sept"] == 9
    assert months["dec"] == 12
    assert len(months) == 24