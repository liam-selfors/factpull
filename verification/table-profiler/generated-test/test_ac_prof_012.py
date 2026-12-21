# hotdocs-criterion: sha256:b57876471447aa35a773c98a5ef987327cb000658b55b85f593e832d71f3f777
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def full_name_of(profile):
    full = field(profile, "full_name")
    return full if full != "" else field(profile, "name")


def test_ac_prof_012_shortened_names_keep_keys_and_links():
    T = "t" * 62
    parent_rows = [["1", "a"], ["2", "b"]]
    child_rows = [["1", "1", "x"], ["2", "1", "y"], ["3", "2", "z"]]

    parent = table_profiler.profile_table(
        T, "s.json", [T + "_id", "v"], parent_rows
    )
    child = table_profiler.profile_table(
        T + ".kids",
        "s.json",
        [T + ".kids_id", T + "_id", "w"],
        child_rows,
    )

    rows_by_table = {
        field(parent, "name"): parent_rows,
        field(child, "name"): child_rows,
    }

    result = table_profiler.find_relationships([parent, child], rows_by_table)

    shorten = table_profiler.shorten_name

    # Parent names and key
    assert field(parent, "name") == T
    assert full_name_of(parent) == T
    assert list(field(parent, "primary_key")) == [shorten(T + "_id")]

    # Child full name and key
    assert field(child, "full_name") == T + "_kids"
    assert list(field(child, "primary_key")) == [shorten(T + "_kids_id")]

    # Exactly one inclusion, child -> parent on the shortened T_id column
    result = list(result)
    assert len(result) == 1
    inc = result[0]
    assert field(inc, "from_table") == field(child, "name")
    assert field(inc, "from_column") == shorten(T + "_id")
    assert field(inc, "to_table") == field(parent, "name")
    assert field(inc, "to_column") == shorten(T + "_id")