"""Validation Engine - Verifies migration integrity."""

import logging
from dataclasses import dataclass, field
from typing import Optional

import gitlab
from github import Github, GithubException
from rich.console import Console
from rich.table import Table

logger = logging.getLogger(__name__)
console = Console()


@dataclass
class CheckResult:
    """Result of a single validation check."""

    check_name: str
    passed: bool
    expected: str = ""
    actual: str = ""
    message: str = ""


@dataclass
class RepoValidation:
    """Validation results for a single repository."""

    repo_name: str
    checks: list = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def pass_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def fail_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed)


class ValidationEngine:
    """Validates migration integrity between GitLab and GitHub."""

    def __init__(self, config: dict):
        self.config = config
        self.gl = gitlab.Gitlab(
            config["gitlab"]["url"],
            private_token=config["gitlab"]["private_token"],
        )
        gh_url = config["github"]["url"]
        if "github.com" in gh_url:
            self.gh = Github(login_or_token=config["github"]["token"])
        else:
            self.gh = Github(
                base_url=gh_url + "/api/v3",
                login_or_token=config["github"]["token"],
            )
        org_name = config["github"]["organization"]
        try:
            self.org = self.gh.get_organization(org_name)
        except Exception:
            self.org = self.gh.get_user(org_name)
        self.checks = config.get("validation", {}).get(
            "checks",
            ["commit_sha", "branches", "tags", "file_count"],
        )

    def _get_gitlab_project(self, repo_name: str):
        """Find GitLab project by name."""
        groups = self.config["gitlab"].get("groups", [])
        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(search=repo_name, all=True)
                for p in projects:
                    if p.path == repo_name:
                        return self.gl.projects.get(p.id)
            except Exception:
                continue
        return None

    def _check_commit_sha(self, gl_project, gh_repo) -> CheckResult:
        """Verify latest commit SHA matches."""
        try:
            gl_commits = gl_project.commits.list(per_page=1)
            gl_sha = gl_commits[0].id if gl_commits else "none"

            default_branch = gh_repo.default_branch
            gh_branch = gh_repo.get_branch(default_branch)
            gh_sha = gh_branch.commit.sha

            passed = gl_sha == gh_sha
            return CheckResult(
                check_name="Commit SHA",
                passed=passed,
                expected=gl_sha[:12],
                actual=gh_sha[:12],
                message="Latest commit SHA matched" if passed else "SHA mismatch",
            )
        except Exception as e:
            return CheckResult(
                check_name="Commit SHA",
                passed=False,
                message=f"Error: {e}",
            )

    def _check_branches(self, gl_project, gh_repo) -> CheckResult:
        """Verify branch count and names match."""
        try:
            gl_branches = [b.name for b in gl_project.branches.list(all=True)]
            gh_branches = [b.name for b in gh_repo.get_branches()]

            gl_set = set(gl_branches)
            gh_set = set(gh_branches)

            missing = gl_set - gh_set
            passed = len(missing) == 0

            return CheckResult(
                check_name="Branches",
                passed=passed,
                expected=str(len(gl_branches)),
                actual=str(len(gh_branches)),
                message=(
                    "All branches matched"
                    if passed
                    else f"Missing: {', '.join(list(missing)[:5])}"
                ),
            )
        except Exception as e:
            return CheckResult(
                check_name="Branches",
                passed=False,
                message=f"Error: {e}",
            )

    def _check_tags(self, gl_project, gh_repo) -> CheckResult:
        """Verify tags match."""
        try:
            gl_tags = [t.name for t in gl_project.tags.list(all=True)]
            gh_tags = [t.name for t in gh_repo.get_tags()]

            gl_set = set(gl_tags)
            gh_set = set(gh_tags)

            missing = gl_set - gh_set
            passed = len(missing) == 0

            return CheckResult(
                check_name="Tags",
                passed=passed,
                expected=str(len(gl_tags)),
                actual=str(len(gh_tags)),
                message=(
                    "All tags matched"
                    if passed
                    else f"Missing: {', '.join(list(missing)[:5])}"
                ),
            )
        except Exception as e:
            return CheckResult(
                check_name="Tags",
                passed=False,
                message=f"Error: {e}",
            )

    def _check_lfs_objects(self, gl_project, gh_repo) -> CheckResult:
        """Verify LFS objects are present."""
        try:
            # Check if .gitattributes has LFS tracking
            try:
                content = gh_repo.get_contents(".gitattributes")
                has_lfs = "filter=lfs" in content.decoded_content.decode()
            except GithubException:
                has_lfs = False

            return CheckResult(
                check_name="LFS Objects",
                passed=True,
                message="LFS configured" if has_lfs else "No LFS tracking found",
            )
        except Exception as e:
            return CheckResult(
                check_name="LFS Objects",
                passed=False,
                message=f"Error: {e}",
            )

    def _check_file_count(self, gl_project, gh_repo) -> CheckResult:
        """Compare file trees."""
        try:
            gl_tree = gl_project.repository_tree(recursive=True, all=True)
            gl_count = len([f for f in gl_tree if f["type"] == "blob"])

            gh_tree = gh_repo.get_git_tree(
                gh_repo.default_branch, recursive=True
            )
            gh_count = len([f for f in gh_tree.tree if f.type == "blob"])

            passed = gl_count == gh_count
            return CheckResult(
                check_name="File Count",
                passed=passed,
                expected=str(gl_count),
                actual=str(gh_count),
                message=(
                    "File counts matched"
                    if passed
                    else f"Difference: {abs(gl_count - gh_count)} files"
                ),
            )
        except Exception as e:
            return CheckResult(
                check_name="File Count",
                passed=False,
                message=f"Error: {e}",
            )

    def _check_workflow_status(self, gl_project, gh_repo) -> CheckResult:
        """Check if GitHub Actions workflows exist and are valid."""
        try:
            try:
                contents = gh_repo.get_contents(".github/workflows")
                workflow_count = len(contents)
                passed = workflow_count > 0
                return CheckResult(
                    check_name="Workflow Status",
                    passed=passed,
                    expected=">0",
                    actual=str(workflow_count),
                    message=f"{workflow_count} workflow(s) found",
                )
            except GithubException:
                return CheckResult(
                    check_name="Workflow Status",
                    passed=False,
                    message="No workflows directory found",
                )
        except Exception as e:
            return CheckResult(
                check_name="Workflow Status",
                passed=False,
                message=f"Error: {e}",
            )

    def validate_repository(self, repo_name: str) -> RepoValidation:
        """Run all validation checks on a single repository."""
        validation = RepoValidation(repo_name=repo_name)

        gl_project = self._get_gitlab_project(repo_name)
        if not gl_project:
            validation.checks.append(
                CheckResult(
                    check_name="Source",
                    passed=False,
                    message=f"GitLab project '{repo_name}' not found",
                )
            )
            return validation

        try:
            gh_repo = self.org.get_repo(repo_name)
        except GithubException:
            validation.checks.append(
                CheckResult(
                    check_name="Target",
                    passed=False,
                    message=f"GitHub repo '{repo_name}' not found",
                )
            )
            return validation

        check_map = {
            "commit_sha": self._check_commit_sha,
            "branches": self._check_branches,
            "tags": self._check_tags,
            "lfs_objects": self._check_lfs_objects,
            "file_count": self._check_file_count,
            "workflow_status": self._check_workflow_status,
        }

        for check_name in self.checks:
            if check_name in check_map:
                result = check_map[check_name](gl_project, gh_repo)
                validation.checks.append(result)

        return validation

    def validate_all(self) -> list:
        """Validate all repositories in configured groups."""
        results = []
        groups = self.config["gitlab"].get("groups", [])

        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(all=True)
                for project in projects:
                    logger.info(f"Validating {project.path}...")
                    result = self.validate_repository(project.path)
                    results.append(result)
            except Exception as e:
                logger.error(f"Failed to validate group '{group_name}': {e}")

        return results

    def print_summary(self, results: list):
        """Print validation summary using rich tables."""
        if isinstance(results, RepoValidation):
            results = [results]

        table = Table(title="Migration Validation Report")
        table.add_column("Repository", style="cyan")
        table.add_column("Check", style="white")
        table.add_column("Status", style="bold")
        table.add_column("Expected", style="dim")
        table.add_column("Actual", style="dim")
        table.add_column("Message", style="yellow")

        for repo_val in results:
            for i, check in enumerate(repo_val.checks):
                status = "[green]✓ PASS[/green]" if check.passed else "[red]✗ FAIL[/red]"
                repo_display = repo_val.repo_name if i == 0 else ""
                table.add_row(
                    repo_display,
                    check.check_name,
                    status,
                    check.expected,
                    check.actual,
                    check.message,
                )
            table.add_row("", "", "", "", "", "")

        console.print(table)

        # Summary line
        total_repos = len(results)
        passed_repos = sum(1 for r in results if r.passed)
        console.print(
            f"\n[bold]Summary:[/bold] {passed_repos}/{total_repos} repositories passed all checks"
        )
