# hotdocs-criterion: sha256:f7ed52d443cee90f21c9b794d665397348cfdfe0bc53ec98f337df923c067fc3
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows_by_table(pairs):
    return {field(profile, "name"): rows for profile, rows in pairs}


def _as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_no_value_only_link_to_row_count_key():
    r_rows = [["1", "a"], ["2", "b"]]
    q_rows = [["10", "1"], ["11", "2"]]
    r = table_profiler.profile_table("rep.sec", "r.json", ["rep.sec_id", "x"], r_rows)
    q = table_profiler.profile_table("lines", "l.csv", ["line_no", "qty"], q_rows)
    rows_by_table = _rows_by_table([(r, r_rows), (q, q_rows)])

    result = table_profiler.find_relationships([r, q], rows_by_table)

    from_columns = [field(inc, "from_column") for inc in result]
    assert "qty" not in from_columns, [_as_tuple(inc) for inc in result]


def test_value_only_link_to_non_row_count_key_is_kept():
    e_rows = [["7", "9"], ["8", "9"], ["9", "9"]]
    k_rows = [["a", "7"], ["b", "9"]]
    e = table_profiler.profile_table("staff", "s.csv", ["code", "boss"], e_rows)
    k = table_profiler.profile_table("teams", "t.csv", ["team", "lead"], k_rows)
    rows_by_table = _rows_by_table([(e, e_rows), (k, k_rows)])

    result = table_profiler.find_relationships([e, k], rows_by_table)

    tuples = [_as_tuple(inc) for inc in result]
    assert ("teams", "lead", "staff", "code") in tuples, tuples