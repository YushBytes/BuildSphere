import pytest

from src.security import slugify, safe_join, PROJECT_SLUG_RE


def test_slugify_basic():
    assert slugify("My Cool Gym!") == "my-cool-gym"


def test_slugify_path_traversal_attempt_becomes_harmless():
    slug = slugify("../../etc/passwd")
    assert "/" not in slug
    assert ".." not in slug


def test_slugify_empty_falls_back_to_default():
    assert slugify("   ") == "project"


def test_safe_join_allows_valid_subdirectory(tmp_path):
    result = safe_join(tmp_path, "my-project")
    assert result == (tmp_path.resolve() / "my-project")


def test_safe_join_rejects_parent_traversal(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "../../etc")


def test_safe_join_rejects_absolute_path(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "/etc/passwd")


def test_safe_join_rejects_slashes_in_name(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "foo/bar")


def test_project_slug_regex_rejects_dots_and_slashes():
    assert PROJECT_SLUG_RE.match("valid-name-123")
    assert not PROJECT_SLUG_RE.match("../escape")
    assert not PROJECT_SLUG_RE.match("a/b")
    assert not PROJECT_SLUG_RE.match("")
