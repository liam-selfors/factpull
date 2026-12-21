# hotdocs-criterion: sha256:563339671bcf7e1220844d34a3d6a6c2cf2ced7afd0fa7760e60a4d40fd79294
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def inclusion_tuple(inc):
    return (
        field(inc, "from_table"),
        field(inc, "from_column"),
        field(inc, "to_table"),
        field(inc, "to_column"),
    )


def run(tables):
    """tables: list of (profile, rows). Returns list of inclusion tuples."""
    profiles = [p for p, _ in tables]
    rows_by_table = {field(p, "name"): rows for p, rows in tables}
    result = table_profiler.find_relationships(profiles, rows_by_table)
    return [inclusion_tuple(inc) for inc in result]


def staff_and_teams():
    e_rows = [["7", "9"], ["8", "9"], ["9", "9"]]
    e = table_profiler.profile_table("staff", "s.csv", ["code", "boss"], e_rows)
    k_rows = [["a", "7"], ["b", "9"]]
    k = table_profiler.profile_table("teams", "t.csv", ["team", "lead"], k_rows)
    return (e, e_rows), (k, k_rows)


def test_row_count_key_does_not_get_link_without_name_match():
    r_rows = [["1", "a"], ["2", "b"]]
    r = table_profiler.profile_table("rep.sec", "r.json", ["rep.sec_id", "x"], r_rows)
    q_rows = [["10", "1"], ["11", "2"]]
    q = table_profiler.profile_table("lines", "l.csv", ["line_no", "qty"], q_rows)

    inclusions = run([(r, r_rows), (q, q_rows)])

    assert not any(inc[1] == "qty" for inc in inclusions), inclusions


def test_non_row_count_key_gets_link():
    e_pair, k_pair = staff_and_teams()

    inclusions = run([e_pair, k_pair])

    assert ("teams", "lead", "staff", "code") in inclusions, inclusions


def test_row_count_table_does_not_hide_other_tables_link():
    e_pair, k_pair = staff_and_teams()
    v_rows = [[str(n), "n" + str(n)] for n in range(1, 13)]
    v = table_profiler.profile_table("visits", "v.csv", ["visit_id", "note"], v_rows)

    inclusions = run([e_pair, k_pair, (v, v_rows)])

    assert ("teams", "lead", "staff", "code") in inclusions, inclusions