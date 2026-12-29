"""The ``check_broken_paths`` check: flags relative/root-relative paths that don't exist on disk."""

from markdown_checker.checks.base import BaseCheck
from markdown_checker.models import Config
from markdown_checker.models import MarkdownPath
from markdown_checker.utils.extract_links import MarkdownLinks
from markdown_checker.utils.url_pipeline import URLCheckService


class BrokenPathsCheck(BaseCheck[MarkdownPath]):
    """Check for relative paths in markdown files that do not exist on disk."""

    name = "check_broken_paths"
    link_type = "paths"

    def run(
        self,
        links: MarkdownLinks,
        config: Config | None = None,
        service: URLCheckService | None = None,
    ) -> list[MarkdownPath]:
        """Report missing paths and, when enabled, case mismatches as errors.

        Use the on-disk spelling as the resolved path for a case mismatch
        so it is also visible in the Markdown report.
        """
        detected_issues: list[MarkdownPath] = []
        for path in links.paths:
            mismatch = path.case_mismatch() if config and config.detect_case_mismatch else None
            if mismatch is not None:
                path.resolved_path = mismatch
                path.issue = f"has a case mismatch with {mismatch.as_posix()}"
                detected_issues.append(path)
            elif not path.exists():
                path.resolved_path = path.get_full_path()
                path.issue = f"could not be found at {path.resolved_path.as_posix()}"
                detected_issues.append(path)
        return detected_issues
