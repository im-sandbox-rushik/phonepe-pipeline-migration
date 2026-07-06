"""Feature Mapper - Maps GitLab CI/CD features to GitHub Actions equivalents.

Provides comprehensive mapping rules and conversion logic for all
GitLab CI/CD features to their GitHub Actions counterparts.
"""

import logging
import re
from typing import Any, Optional

from .models import ConversionIssue, FeatureMapping, FeatureSupport

logger = logging.getLogger(__name__)

# GitLab CI variable → GitHub Actions context mapping
VARIABLE_MAP = {
    # Pipeline/workflow
    "$CI_PIPELINE_ID": "${{ github.run_id }}",
    "$CI_PIPELINE_IID": "${{ github.run_number }}",
    "$CI_PIPELINE_URL": "${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}",
    "$CI_PIPELINE_SOURCE": "${{ github.event_name }}",
    # Project/repo
    "$CI_PROJECT_ID": "${{ github.repository_id }}",
    "$CI_PROJECT_NAME": "${{ github.event.repository.name }}",
    "$CI_PROJECT_PATH": "${{ github.repository }}",
    "$CI_PROJECT_URL": "${{ github.server_url }}/${{ github.repository }}",
    "$CI_PROJECT_DIR": "${{ github.workspace }}",
    "$CI_PROJECT_NAMESPACE": "${{ github.repository_owner }}",
    # Commit
    "$CI_COMMIT_SHA": "${{ github.sha }}",
    "$CI_COMMIT_SHORT_SHA": "${{ github.sha }}",
    "$CI_COMMIT_BRANCH": "${{ github.ref_name }}",
    "$CI_COMMIT_REF_NAME": "${{ github.ref_name }}",
    "$CI_COMMIT_REF_SLUG": "${{ github.ref_name }}",
    "$CI_COMMIT_TAG": "${{ github.ref_name }}",
    "$CI_COMMIT_MESSAGE": "${{ github.event.head_commit.message }}",
    "$CI_COMMIT_AUTHOR": "${{ github.actor }}",
    # Branch
    "$CI_DEFAULT_BRANCH": "${{ github.event.repository.default_branch }}",
    "$CI_MERGE_REQUEST_SOURCE_BRANCH_NAME": "${{ github.head_ref }}",
    "$CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "${{ github.base_ref }}",
    "$CI_MERGE_REQUEST_IID": "${{ github.event.pull_request.number }}",
    # Job/step
    "$CI_JOB_ID": "${{ github.job }}",
    "$CI_JOB_NAME": "${{ github.job }}",
    "$CI_JOB_STAGE": "${{ github.job }}",
    "$CI_JOB_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
    "$CI_JOB_URL": "${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}",
    # Registry
    "$CI_REGISTRY": "ghcr.io",
    "$CI_REGISTRY_IMAGE": "ghcr.io/${{ github.repository }}",
    "$CI_REGISTRY_USER": "${{ github.actor }}",
    "$CI_REGISTRY_PASSWORD": "${{ secrets.GITHUB_TOKEN }}",
    # Runner
    "$CI_RUNNER_ID": "${{ runner.name }}",
    "$CI_RUNNER_TAGS": "",
    # Server
    "$CI_SERVER_URL": "${{ github.server_url }}",
    "$CI_API_V4_URL": "${{ github.api_url }}",
    "$GITLAB_USER_LOGIN": "${{ github.actor }}",
    "$GITLAB_USER_EMAIL": "${{ github.actor }}@users.noreply.github.com",
}

# Runner tag → GitHub runner label mapping
RUNNER_TAG_MAP = {
    "docker": "self-hosted",
    "linux": "ubuntu-latest",
    "windows": "windows-latest",
    "macos": "macos-latest",
    "kubernetes": "self-hosted",
    "k8s": "self-hosted",
    "gpu": "self-hosted",
    "large": "ubuntu-latest-xl",
    "xlarge": "ubuntu-latest-xl",
    "shared": "ubuntu-latest",
}

# Feature support matrix
FEATURE_MATRIX = {
    "stages": FeatureMapping("stages", "jobs with needs", FeatureSupport.FULL,
                             "Stages map to job dependencies via 'needs'"),
    "jobs": FeatureMapping("jobs", "jobs", FeatureSupport.FULL,
                           "Direct mapping"),
    "variables": FeatureMapping("variables", "env", FeatureSupport.FULL,
                                "Global and job-level variables"),
    "rules": FeatureMapping("rules", "if conditions", FeatureSupport.PARTIAL,
                            "Complex rules may need manual adjustment"),
    "only/except": FeatureMapping("only/except", "on triggers + if", FeatureSupport.PARTIAL,
                                  "Legacy keywords, limited mapping"),
    "workflow_rules": FeatureMapping("workflow:rules", "on + concurrency", FeatureSupport.PARTIAL,
                                    "Workflow-level filtering"),
    "needs": FeatureMapping("needs", "needs", FeatureSupport.FULL,
                            "Direct mapping"),
    "matrix": FeatureMapping("parallel:matrix", "strategy.matrix", FeatureSupport.FULL,
                             "Matrix builds supported"),
    "artifacts": FeatureMapping("artifacts", "actions/upload-artifact", FeatureSupport.FULL,
                                "Via upload/download-artifact actions"),
    "cache": FeatureMapping("cache", "actions/cache", FeatureSupport.FULL,
                            "Via cache action"),
    "services": FeatureMapping("services", "services", FeatureSupport.FULL,
                               "Docker service containers"),
    "container": FeatureMapping("image", "container", FeatureSupport.FULL,
                                "Job container specification"),
    "environment": FeatureMapping("environment", "environment", FeatureSupport.FULL,
                                  "GitHub environments with protection rules"),
    "manual_approval": FeatureMapping("when:manual", "environment protection", FeatureSupport.PARTIAL,
                                      "Requires environment protection rules setup"),
    "scheduled": FeatureMapping("schedules", "schedule trigger", FeatureSupport.FULL,
                                "Cron-based scheduling"),
    "child_pipelines": FeatureMapping("trigger:include", "workflow_call", FeatureSupport.PARTIAL,
                                      "Reusable workflows as equivalent"),
    "parent_pipelines": FeatureMapping("trigger", "workflow_dispatch", FeatureSupport.PARTIAL,
                                       "Cross-repo triggering differs"),
    "include_local": FeatureMapping("include:local", "reusable workflows", FeatureSupport.PARTIAL,
                                    "Convert to reusable workflows"),
    "include_project": FeatureMapping("include:project", "reusable workflows (cross-repo)", FeatureSupport.PARTIAL,
                                      "Requires org-level reusable workflows"),
    "include_remote": FeatureMapping("include:remote", "reusable workflows (URL)", FeatureSupport.PARTIAL,
                                     "Remote references need conversion"),
    "include_template": FeatureMapping("include:template", "starter workflows", FeatureSupport.MANUAL,
                                       "GitLab templates need manual equivalent"),
    "extends": FeatureMapping("extends", "reusable workflows/YAML anchors", FeatureSupport.FULL,
                              "Resolved during conversion"),
    "secrets": FeatureMapping("CI/CD variables", "secrets/vars", FeatureSupport.FULL,
                              "GitHub Secrets and Variables"),
    "runner_tags": FeatureMapping("tags", "runs-on labels", FeatureSupport.PARTIAL,
                                  "Custom runner labels needed"),
    "deployment": FeatureMapping("environment + deploy", "environment + deployment", FeatureSupport.FULL,
                                 "GitHub deployment environments"),
    "release": FeatureMapping("release", "actions/create-release", FeatureSupport.FULL,
                              "Via release action"),
    "retry": FeatureMapping("retry", "custom retry logic", FeatureSupport.PARTIAL,
                            "No native retry, needs wrapper"),
    "timeout": FeatureMapping("timeout", "timeout-minutes", FeatureSupport.FULL,
                              "Job timeout supported"),
    "interruptible": FeatureMapping("interruptible", "concurrency.cancel-in-progress", FeatureSupport.FULL,
                                    "Concurrency group with cancel"),
    "resource_group": FeatureMapping("resource_group", "concurrency", FeatureSupport.FULL,
                                     "Concurrency groups"),
    "dind": FeatureMapping("docker-in-docker", "docker actions", FeatureSupport.PARTIAL,
                           "DinD needs different approach on GitHub"),
    "multi_project": FeatureMapping("multi-project pipelines", "workflow_dispatch + repository_dispatch",
                                    FeatureSupport.MANUAL,
                                    "Complex cross-repo triggers need manual setup"),
    "dynamic_pipelines": FeatureMapping("dynamic child pipelines", "dynamic matrix/reusable workflows",
                                        FeatureSupport.MANUAL,
                                        "Generated pipelines need alternative approach"),
    "pages": FeatureMapping("pages", "actions/deploy-pages", FeatureSupport.FULL,
                            "GitHub Pages deployment action"),
}


class FeatureMapper:
    """Maps GitLab CI/CD features to GitHub Actions equivalents."""

    def __init__(self):
        self.issues: list[ConversionIssue] = []

    def map_variables(self, variables: dict) -> dict:
        """Convert GitLab CI variables to GitHub Actions env format."""
        env = {}
        for key, value in variables.items():
            if isinstance(value, dict):
                val = value.get("value", "")
            else:
                val = str(value)
            # Translate variable references
            env[key] = self._translate_variable_refs(val)
        return env

    def _translate_variable_refs(self, value: str) -> str:
        """Replace GitLab CI variable references with GitHub equivalents."""
        result = value
        for gl_var, gh_var in VARIABLE_MAP.items():
            result = result.replace(gl_var, gh_var)

        # Handle remaining $VAR or ${VAR} patterns → ${{ env.VAR }}
        result = re.sub(
            r'\$\{?([A-Z_][A-Z0-9_]*)\}?',
            lambda m: VARIABLE_MAP.get(
                f"${m.group(1)}",
                f"${{{{ env.{m.group(1)} }}}}"
            ),
            result,
        )
        return result

    def map_rules_to_conditions(self, rules: list) -> dict:
        """Convert GitLab rules to GitHub Actions job-level conditions."""
        conditions = []
        trigger_config = {}

        for rule in rules:
            if rule.condition:
                gh_condition = self._convert_rule_condition(rule.condition)
                if gh_condition:
                    conditions.append(gh_condition)

            if rule.changes:
                # Map to paths filter on push/PR trigger
                trigger_config["paths"] = rule.changes

            if rule.exists:
                # No direct equivalent - use hashFiles or custom step
                self.issues.append(ConversionIssue(
                    severity="warning",
                    feature="rules:exists",
                    message=f"rules:exists ({rule.exists}) has no direct equivalent",
                    suggestion="Use hashFiles() or a conditional step to check file existence",
                ))

        result = {}
        if conditions:
            result["if"] = " || ".join(conditions)
        if trigger_config:
            result["trigger_paths"] = trigger_config.get("paths", [])
        return result

    def _convert_rule_condition(self, condition: str) -> str:
        """Convert a GitLab rule condition to GitHub Actions 'if' expression."""
        gh_cond = condition

        # Variable replacements
        for gl_var, gh_var in VARIABLE_MAP.items():
            gl_var_clean = gl_var.lstrip("$")
            gh_cond = gh_cond.replace(f"${gl_var_clean}", gh_var)
            gh_cond = gh_cond.replace(f"${{{gl_var_clean}}}", gh_var)

        # Common pattern conversions
        patterns = [
            # Branch matching
            (r'\$CI_COMMIT_BRANCH\s*==\s*"([^"]+)"',
             r"github.ref_name == '\1'"),
            (r'\$CI_COMMIT_BRANCH\s*=~\s*/([^/]+)/',
             r"contains(github.ref_name, '\1')"),
            # Tag matching
            (r'\$CI_COMMIT_TAG', "startsWith(github.ref, 'refs/tags/')"),
            # MR/PR - handle both translated and untranslated forms
            (r'\$\{\{\s*github\.event_name\s*\}\}\s*==\s*"merge_request_event"',
             "github.event_name == 'pull_request'"),
            (r'\$CI_PIPELINE_SOURCE\s*==\s*"merge_request_event"',
             "github.event_name == 'pull_request'"),
            (r'"merge_request_event"', "'pull_request'"),
            (r'\$CI_PIPELINE_SOURCE\s*==\s*"push"',
             "github.event_name == 'push'"),
            (r'\$CI_PIPELINE_SOURCE\s*==\s*"schedule"',
             "github.event_name == 'schedule'"),
            (r'\$CI_PIPELINE_SOURCE\s*==\s*"web"',
             "github.event_name == 'workflow_dispatch'"),
            # Default branch
            (r'\$CI_COMMIT_BRANCH\s*==\s*\$CI_DEFAULT_BRANCH',
             "github.ref_name == github.event.repository.default_branch"),
        ]

        for pattern, replacement in patterns:
            gh_cond = re.sub(pattern, replacement, gh_cond)

        # If we couldn't fully convert, add a warning
        if "$CI_" in gh_cond or "$GITLAB" in gh_cond:
            self.issues.append(ConversionIssue(
                severity="warning",
                feature="rules:if",
                message=f"Rule condition may need manual review: {condition}",
                suggestion="Check converted condition for accuracy",
            ))

        return gh_cond

    def map_runner_tags(self, tags: list) -> str:
        """Map GitLab runner tags to GitHub Actions runs-on label."""
        if not tags:
            return "self-hosted"

        labels = []
        for tag in tags:
            tag_lower = tag.lower()
            if tag_lower in RUNNER_TAG_MAP:
                labels.append(RUNNER_TAG_MAP[tag_lower])
            else:
                labels.append(tag)
                self.issues.append(ConversionIssue(
                    severity="info",
                    feature="runner_tags",
                    message=f"Runner tag '{tag}' mapped as custom label",
                    suggestion=f"Ensure self-hosted runner has label '{tag}'",
                ))

        # If single label, return string; if multiple, return list format
        if len(labels) == 1:
            return labels[0]
        return labels

    def map_only_except(self, only: Any, except_: Any) -> dict:
        """Convert legacy only/except to trigger configuration."""
        trigger = {}

        if only:
            if isinstance(only, list):
                branches = [b for b in only if not b.startswith("/")]
                tags = [b for b in only if b.startswith("/")]
                if branches:
                    trigger["branches"] = branches
                if tags:
                    trigger["tags"] = True
            elif isinstance(only, dict):
                if "refs" in only:
                    trigger["branches"] = only["refs"]
                if "changes" in only:
                    trigger["paths"] = only["changes"]

        if except_:
            if isinstance(except_, list):
                trigger["branches-ignore"] = except_
            elif isinstance(except_, dict):
                if "refs" in except_:
                    trigger["branches-ignore"] = except_["refs"]
                if "changes" in except_:
                    trigger["paths-ignore"] = except_["changes"]

        self.issues.append(ConversionIssue(
            severity="info",
            feature="only/except",
            message="Legacy only/except converted to trigger config",
            suggestion="Consider using workflow-level 'on' filters",
        ))
        return trigger

    def map_retry(self, retry: Any) -> dict:
        """Map GitLab retry to a retry wrapper step."""
        if isinstance(retry, int):
            max_retry = retry
        elif isinstance(retry, dict):
            max_retry = retry.get("max", 2)
        else:
            return {}

        self.issues.append(ConversionIssue(
            severity="info",
            feature="retry",
            message=f"Job retry ({max_retry}) converted to step-level retry",
            suggestion="GitHub Actions doesn't have native job retry; using nick-fields/retry action",
        ))
        return {"max_attempts": max_retry, "action": "nick-fields/retry@v3"}

    def map_timeout(self, timeout: str) -> int:
        """Convert GitLab timeout string to GitHub timeout-minutes."""
        if not timeout:
            return 360  # Default 6 hours

        # Parse formats like "1h 30m", "3600", "30 minutes"
        total_minutes = 0
        hours = re.search(r'(\d+)\s*h', timeout)
        minutes = re.search(r'(\d+)\s*m', timeout)

        if hours:
            total_minutes += int(hours.group(1)) * 60
        if minutes:
            total_minutes += int(minutes.group(1))

        if not hours and not minutes:
            # Try as seconds
            try:
                total_minutes = int(timeout) // 60
            except ValueError:
                total_minutes = 360

        return max(1, total_minutes)

    def map_environment(self, env) -> dict:
        """Map GitLab environment to GitHub environment."""
        if not env:
            return {}

        result = {"name": env.name}
        if env.url:
            result["url"] = self._translate_variable_refs(env.url)
        return result

    def get_feature_matrix(self) -> list[FeatureMapping]:
        """Return the complete feature support matrix."""
        return list(FEATURE_MATRIX.values())

    def get_unsupported_features(self, pipeline) -> list[FeatureMapping]:
        """Identify features used in pipeline that are unsupported."""
        unsupported = []
        for job in pipeline.jobs.values():
            if job.trigger and isinstance(job.trigger, dict):
                if "include" in job.trigger:
                    unsupported.append(FEATURE_MATRIX.get("dynamic_pipelines"))
                elif "project" in job.trigger:
                    unsupported.append(FEATURE_MATRIX.get("multi_project"))
        return [f for f in unsupported if f]
