# hotdocs-criterion: sha256:6f248edab9a1ad8b37c3f76a3c78017d4880c36739a47d83b73c2648501ef3ad
"""AC-TMOD-008: surrogate_key_name shortens an over-long "<entity>_key" name.

Covers: R-TMOD-002
"""

import table_modeler


ENTITY = "e" * 60
EXPECTED = "e" * 54 + "_97b92840"


def test_entity_name_is_sixty_characters():
    assert len(ENTITY) == 60
    assert ENTITY == "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"


def test_expected_literal_matches_criterion():
    assert EXPECTED == "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee_97b92840"
    assert len(EXPECTED) == 63


def test_surrogate_key_name_shortens_long_entity_key(tmp_path):
    # A fresh, empty repo_root has no gen/ directory, so the real
    # table-profiler is loaded from the tool's own copy.
    result = table_modeler.surrogate_key_name(ENTITY, repo_root=str(tmp_path))
    assert result == "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee_97b92840"
    assert len(result) == 63


def test_surrogate_key_name_with_default_repo_root():
    result = table_modeler.surrogate_key_name(ENTITY)
    assert result == EXPECTED
    assert len(result) == 63