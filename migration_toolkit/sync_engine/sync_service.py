"""Synchronization Service - Handles incremental GitLab → GitHub sync."""

import logging
import time
import json
import subprocess
import tempfile
import shutil
from pathlib import Path
from datetime import datetime
from typing import Optional

import gitlab
from github import Github, GithubException

logger = logging.getLogger(__name__)


class SyncService:
    """Incremental synchronization from GitLab to GitHub."""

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
        self.sync_config = config.get("sync", {})
        self.state_file = Path("./state/sync_state.json")
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state = self._load_state()

    def _load_state(self) -> dict:
        """Load sync state from disk."""
        if self.state_file.exists():
            with open(self.state_file, "r") as f:
                return json.load(f)
        return {"repos": {}, "last_run": None}

    def _save_state(self):
        """Persist sync state to disk."""
        self.state["last_run"] = datetime.utcnow().isoformat()
        with open(self.state_file, "w") as f:
            json.dump(self.state, f, indent=2)

    def _get_gitlab_repos(self) -> list:
        """Fetch all repositories from configured GitLab groups."""
        repos = []
        groups = self.config["gitlab"].get("groups", [])
        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(all=True, include_subgroups=True)
                repos.extend(projects)
                logger.info(f"Found {len(projects)} repos in group '{group_name}'")
            except Exception as e:
                logger.error(f"Failed to fetch group '{group_name}': {e}")
        return repos

    def _needs_sync(self, gl_project) -> bool:
        """Check if a repository needs synchronization."""
        repo_state = self.state["repos"].get(str(gl_project.id), {})
        last_synced = repo_state.get("last_activity_at")
        if not last_synced:
            return True
        return gl_project.last_activity_at > last_synced

    def _ensure_github_repo(self, name: str, description: str = "") -> object:
        """Create GitHub repo if it doesn't exist."""
        try:
            return self.org.get_repo(name)
        except GithubException:
            logger.info(f"Creating GitHub repo: {name}")
            return self.org.create_repo(
                name=name,
                description=description,
                private=True,
                auto_init=False,
            )

    def _disable_branch_protection(self, gh_repo) -> dict:
        """Temporarily disable branch protection for mirror push."""
        protections = {}
        try:
            default_branch = gh_repo.default_branch
            branch = gh_repo.get_branch(default_branch)
            if branch.protected:
                logger.info(f"Disabling protection on {gh_repo.name}/{default_branch}")
                branch.remove_protection()
                protections[default_branch] = True
        except Exception as e:
            logger.debug(f"No protection to disable: {e}")
        return protections

    def _restore_branch_protection(self, gh_repo, protections: dict):
        """Re-enable branch protection after push."""
        for branch_name in protections:
            try:
                branch = gh_repo.get_branch(branch_name)
                branch.edit_protection(
                    enforce_admins=False,
                    allow_force_pushes=False,
                )
                logger.info(f"Restored protection on {gh_repo.name}/{branch_name}")
            except Exception as e:
                logger.warning(f"Could not restore protection on {branch_name}: {e}")

    def _sync_repository(self, gl_project) -> dict:
        """Sync a single repository from GitLab to GitHub."""
        repo_name = gl_project.path
        result = {"name": repo_name, "status": "success", "details": {}}

        try:
            # Get full project details
            project = self.gl.projects.get(gl_project.id)

            # Ensure GitHub repo exists
            gh_repo = self._ensure_github_repo(
                repo_name, project.description or ""
            )

            # Disable branch protection for mirror push
            protections = self._disable_branch_protection(gh_repo)

            # Clone/mirror the repository
            with tempfile.TemporaryDirectory() as tmp_dir:
                clone_path = Path(tmp_dir) / repo_name

                # Clone from GitLab as mirror
                gitlab_url = project.http_url_to_repo
                # Use token in URL for auth
                token = self.config["gitlab"]["private_token"]
                auth_url = gitlab_url.replace(
                    "https://", f"https://oauth2:{token}@"
                )

                logger.info(f"Cloning {repo_name} from GitLab...")
                subprocess.run(
                    ["git", "clone", "--mirror", auth_url, str(clone_path)],
                    check=True,
                    capture_output=True,
                    text=True,
                )

                # Push to GitHub
                gh_token = self.config["github"]["token"]
                gh_url = f"{self.config['github']['url']}/{self.config['github']['organization']}/{repo_name}.git"
                gh_auth_url = gh_url.replace(
                    "https://", f"https://x-access-token:{gh_token}@"
                )

                logger.info(f"Pushing {repo_name} to GitHub...")
                subprocess.run(
                    ["git", "push", "--mirror", gh_auth_url],
                    cwd=str(clone_path),
                    check=True,
                    capture_output=True,
                    text=True,
                )

                # Handle LFS if enabled
                if self.sync_config.get("include_lfs", True):
                    self._sync_lfs(clone_path, gh_auth_url)

                result["details"] = {
                    "branches": len(project.branches.list(all=True)),
                    "tags": len(project.tags.list(all=True)),
                    "last_commit": project.commits.list(per_page=1)[0].id
                    if project.commits.list(per_page=1)
                    else None,
                }

            # Restore branch protection
            self._restore_branch_protection(gh_repo, protections)

            # Update state
            self.state["repos"][str(gl_project.id)] = {
                "name": repo_name,
                "last_activity_at": gl_project.last_activity_at,
                "last_synced": datetime.utcnow().isoformat(),
                "status": "success",
            }

        except subprocess.CalledProcessError as e:
            result["status"] = "failed"
            result["error"] = f"Git operation failed: {e.stderr}"
            logger.error(f"Sync failed for {repo_name}: {e.stderr}")
        except Exception as e:
            result["status"] = "failed"
            result["error"] = str(e)
            logger.error(f"Sync failed for {repo_name}: {e}")

        return result

    def _sync_lfs(self, repo_path: Path, remote_url: str):
        """Sync LFS objects."""
        try:
            subprocess.run(
                ["git", "lfs", "fetch", "--all"],
                cwd=str(repo_path),
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["git", "lfs", "push", "--all", remote_url],
                cwd=str(repo_path),
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as e:
            logger.warning(f"LFS sync issue: {e.stderr}")

    def _retry_sync(self, gl_project, max_retries: int = 3) -> dict:
        """Retry sync with exponential backoff."""
        retry_delay = self.sync_config.get("retry_delay_seconds", 30)
        for attempt in range(max_retries):
            result = self._sync_repository(gl_project)
            if result["status"] == "success":
                return result
            if attempt < max_retries - 1:
                wait_time = retry_delay * (2 ** attempt)
                logger.warning(
                    f"Retry {attempt + 1}/{max_retries} for {gl_project.path} "
                    f"in {wait_time}s"
                )
                time.sleep(wait_time)
        return result

    def run_sync(self) -> dict:
        """Execute full sync run."""
        logger.info("Starting sync run...")
        repos = self._get_gitlab_repos()
        total = len(repos)
        synced = 0
        failed = []
        skipped = 0

        batch_size = self.sync_config.get("batch_size", 10)
        max_retries = self.sync_config.get("retry_max", 3)

        for i, repo in enumerate(repos):
            if not self._needs_sync(repo):
                skipped += 1
                logger.debug(f"Skipping {repo.path} (no changes)")
                continue

            logger.info(f"[{i+1}/{total}] Syncing {repo.path}...")
            result = self._retry_sync(repo, max_retries)

            if result["status"] == "success":
                synced += 1
            else:
                failed.append(result)

            # Batch pause to avoid rate limiting
            if (i + 1) % batch_size == 0:
                time.sleep(2)

        self._save_state()
        summary = {
            "total": total,
            "synced": synced,
            "skipped": skipped,
            "failed": failed,
            "timestamp": datetime.utcnow().isoformat(),
        }
        logger.info(
            f"Sync complete: {synced} synced, {skipped} skipped, "
            f"{len(failed)} failed out of {total}"
        )
        return summary
