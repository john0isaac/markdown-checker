import os
from unittest.mock import patch

import pytest

from markdown_checker.checks.broken_paths import BrokenPathsCheck
from markdown_checker.models.config import Config
from markdown_checker.models.path import MarkdownPath
from markdown_checker.utils.extract_links import MarkdownLinks


@pytest.fixture
def check():
    return BrokenPathsCheck()


def test_name():
    """Check name matches registry key."""
    assert BrokenPathsCheck.name == "check_broken_paths"


def test_no_paths_returns_empty(check, make_markdown_links):
    """Returns empty list when there are no paths to check."""
    links = make_markdown_links()
    result = check.run(links)
    assert result == []


def test_existing_path_not_reported(check, tmp_path):
    """Existing paths are not reported as broken."""
    target = tmp_path / "exists.md"
    target.write_text("# exists")
    parent = tmp_path / "parent.md"
    path = MarkdownPath(link="./exists.md", line_number=1, file_path=parent)
    links = MarkdownLinks(urls=[], paths=[path])
    result = check.run(links)
    assert result == []


def test_missing_path_reported(check, tmp_path):
    """Missing paths are reported with 'is broken' issue."""
    parent = tmp_path / "parent.md"
    path = MarkdownPath(link="./nonexistent.md", line_number=5, file_path=parent)
    links = MarkdownLinks(urls=[], paths=[path])
    result = check.run(links)
    assert len(result) == 1
    assert result[0].issue == f"could not be found at {path.get_full_path().as_posix()}"
    assert result[0].link == "./nonexistent.md"
    assert result[0].resolved_path == path.get_full_path()


def test_mixed_existing_and_missing(check, tmp_path):
    """Only reports missing paths, not existing ones."""
    target = tmp_path / "exists.md"
    target.write_text("content")
    parent = tmp_path / "parent.md"
    existing = MarkdownPath(link="./exists.md", line_number=1, file_path=parent)
    missing = MarkdownPath(link="./missing.md", line_number=2, file_path=parent)
    links = MarkdownLinks(urls=[], paths=[existing, missing])
    result = check.run(links)
    assert len(result) == 1
    assert result[0].link == "./missing.md"


def test_urls_are_ignored(check, make_markdown_url, make_markdown_links):
    """URLs in the links are not checked by BrokenPathsCheck."""
    links = make_markdown_links(urls=[make_markdown_url("https://example.com")])
    result = check.run(links)
    assert result == []


def test_case_mismatch_on_case_insensitive_filesystem(check, tmp_path):
    """A successful existence check can hide a spelling that breaks on Linux."""
    target = tmp_path / "alfred.jpg"
    target.touch()
    path = MarkdownPath(link="Alfred.jpg", line_number=1, file_path=tmp_path / "index.md")
    links = MarkdownLinks(urls=[], paths=[path])
    with patch.object(MarkdownPath, "exists", return_value=True):
        assert check.run(links) == []
        assert check.run(links, Config(detect_case_mismatch=True)) == [path]
    assert path.issue_level == "error"
    assert "case mismatch" in path.issue
    assert target.as_posix() in path.issue
    assert path.resolved_path == target


@pytest.mark.parametrize("link", ["../assets/Foo%20Bar.png?v=1#part", "/assets/foo%20bar.PNG#part"])
def test_case_mismatch_in_directory_or_file(check, tmp_path, monkeypatch, link):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "Assets" / "Foo Bar.png"
    target.parent.mkdir()
    target.touch()
    (tmp_path / "docs").mkdir()
    path = MarkdownPath(link=link, line_number=2, file_path=tmp_path / "docs" / "index.md")
    assert check.run(MarkdownLinks([], [path]), Config(detect_case_mismatch=True)) == [path]
    assert path.link == link
    assert path.resolved_path == target
    assert target.as_posix() in path.issue


def test_exact_match_in_either_location_wins(check, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "Readme.md").touch()
    (tmp_path / "README.md").touch()
    paths = [MarkdownPath(link, 1, docs / "index.md") for link in ("Readme.md", "README.md")]
    assert check.run(MarkdownLinks([], paths), Config(detect_case_mismatch=True)) == []


def test_case_check_when_source_directory_cannot_be_listed(check, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "Guide.md").touch()
    (tmp_path / "GUIDE.md").touch()
    (tmp_path / "ABOUT.md").touch()
    listdir = os.listdir

    def restricted_listdir(directory):
        if directory == docs:
            raise PermissionError
        return listdir(directory)

    monkeypatch.setattr(os, "listdir", restricted_listdir)
    exact = MarkdownPath("Guide.md", 1, docs / "index.md")
    mismatch = MarkdownPath("About.md", 2, docs / "index.md")
    links = MarkdownLinks([], [exact, mismatch])
    assert check.run(links, Config(detect_case_mismatch=True)) == [mismatch]
    assert "case mismatch" in mismatch.issue
    assert mismatch.resolved_path == tmp_path / "ABOUT.md"


def test_parent_step_through_symlink_preserves_exact_match(check, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs").mkdir()
    assets = tmp_path / "actual" / "assets"
    assets.mkdir(parents=True)
    (assets.parent / "Guide.md").touch()
    (tmp_path / "GUIDE.md").touch()
    try:
        (tmp_path / "alias").symlink_to(assets, target_is_directory=True)
    except OSError:
        pytest.skip("requires directory symlinks")

    path = MarkdownPath("alias/../Guide.md", 1, tmp_path / "docs" / "index.md")
    assert path.exists()
    assert check.run(MarkdownLinks([], [path]), Config(detect_case_mismatch=True)) == []


def test_exact_match_with_parent_step_in_source_path(check, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "Guide.md").touch()
    path = MarkdownPath("Guide.md", 1, tmp_path / "docs" / ".." / "index.md")
    assert check.run(MarkdownLinks([], [path]), Config(detect_case_mismatch=True)) == []


@pytest.mark.parametrize("names", [("README.md", "Readme.md"), ("README.md",)])
def test_ambiguous_case_keeps_missing_path_error(check, tmp_path, monkeypatch, names):
    """Do not guess if multiple spellings match a missing file."""
    monkeypatch.chdir(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in names:
        (docs / name).touch()
    (tmp_path / "ReAdMe.md").touch()
    if (tmp_path / "readme.md").exists():
        pytest.skip("requires distinct case-sensitive directory entries")
    path = MarkdownPath("readme.md", 1, docs / "index.md")
    assert check.run(MarkdownLinks([], [path]), Config(detect_case_mismatch=True)) == [path]
    assert path.issue == f"could not be found at {path.get_full_path().as_posix()}"
