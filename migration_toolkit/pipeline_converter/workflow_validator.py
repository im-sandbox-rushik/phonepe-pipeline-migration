"""Workflow Validator.

Validates generated GitHub Actions workflows for:
- YAML syntax correctness
- Schema compliance
- Dependency graph consistency
- Secret references
- Runner requirements
- Action version pinning
"""

import logging
import subprocess
from pathlib import Path
from typing import Optional

import yaml

from .models import ConversionIssue

logger = logging.getLogger(__name__)

# Valid GitHub Actions trigger events
VALID_EVENTS = frozenset({
    "push", "pull_request", "pull_request_target", "workflow_dispatch",
    "workflow_call", "workflow_run", "schedule", "release", "deployment",
    "deployment_status", "issues", "issue_comment", "create", "delete",
    "fork", "page_build", "public", "registry_package", "repository_dispatch",
    "status", "watch", "label", "milestone", "project", "project_card",
    "project_column",
})

# Required fields per trigger
TRIGGER_REQUIREMENTS = {
    "schedule": ["cron"],
    "workflow_call": [],
    "workflow_dispatch": [],
}


class WorkflowValidator:
    """Validates generated GitHub Actions workflows."""

    def __init__(self):
        self.errors: list[ConversionIssue] = []
        self.warnings: list[ConversionIssue] = []

    def validate(self, workflow: dict, repo_name: str = "") -> dict:
        """Run all validations on a workflow."""
        self.errors = []
        self.warnings = []

        self._validate_structure(workflow)
        self._validate_triggers(workflow.get("on", {}))
        self._validate_jobs(workflow.get("jobs", {}))
        self._validate_dependencies(workflow.get("jobs", {}))
        self._validate_secrets(workflow)
        self._validate_actions(workflow.get("jobs", {}))

        result = {
            "valid": len(self.errors) == 0,
            "errors": [{"message": e.message, "feature": e.feature} for e in self.errors],
            "warnings": [{"message": w.message, "suggestion": w.suggestion} for w in self.warnings],
            "summary": {
                "total_jobs": len(workflow.get("jobs", {})),
                "error_count": len(self.errors),
                "warning_count": len(self.warnings),
            },
        }

        # Try actionlint if available
        lint_result = self._run_actionlint(workflow, repo_name)
        if lint_result:
            result["actionlint"] = lint_result

        return result

    def validate_file(self, filepath: Path) -> dict:
        """Validate a workflow file on disk."""
        try:
            with open(filepath) as f:
                workflow = yaml.safe_load(f)
            if not workflow:
                return {"valid": False, "errors": [{"message": "Empty workflow file"}]}
            return self.validate(workflow, filepath.stem)
        except yaml.YAMLError as e:
            return {"valid": False, "errors": [{"message": f"YAML parse error: {e}"}]}
        except OSError as e:
            return {"valid": False, "errors": [{"message": f"File error: {e}"}]}

    def _validate_structure(self, workflow: dict):
        """Validate top-level workflow structure."""
        if "name" not in workflow:
            self.warnings.append(ConversionIssue(
                severity="warning",
                feature="structure",
                message="Workflow missing 'name' field",
                suggestion="Add a descriptive workflow name",
            ))

        if "on" not in workflow:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="structure",
                message="Workflow missing 'on' trigger definition",
            ))

        if "jobs" not in workflow:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="structure",
                message="Workflow missing 'jobs' definition",
            ))
        elif not workflow["jobs"]:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="structure",
                message="Workflow has no jobs defined",
            ))

    def _validate_triggers(self, triggers: dict):
        """Validate trigger/event configuration."""
        if not triggers:
            return

        for event, config in triggers.items():
            if event not in VALID_EVENTS:
                self.errors.append(ConversionIssue(
                    severity="error",
                    feature="triggers",
                    message=f"Invalid trigger event: '{event}'",
                ))

            if event == "schedule" and isinstance(config, list):
                for schedule in config:
                    if isinstance(schedule, dict) and "cron" in schedule:
                        self._validate_cron(schedule["cron"])

    def _validate_cron(self, cron: str):
        """Basic cron expression validation."""
        parts = cron.split()
        if len(parts) != 5:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="schedule",
                message=f"Invalid cron expression: '{cron}' (expected 5 fields)",
            ))

    def _validate_jobs(self, jobs: dict):
        """Validate individual job configurations."""
        for job_name, job_config in jobs.items():
            if not isinstance(job_config, dict):
                self.errors.append(ConversionIssue(
                    severity="error",
                    feature="jobs",
                    message=f"Job '{job_name}' has invalid configuration",
                    job_name=job_name,
                ))
                continue

            # runs-on is required
            if "runs-on" not in job_config and "uses" not in job_config:
                self.errors.append(ConversionIssue(
                    severity="error",
                    feature="jobs",
                    message=f"Job '{job_name}' missing 'runs-on'",
                    job_name=job_name,
                ))

            # Steps validation
            steps = job_config.get("steps", [])
            if not steps and "uses" not in job_config:
                self.errors.append(ConversionIssue(
                    severity="error",
                    feature="jobs",
                    message=f"Job '{job_name}' has no steps",
                    job_name=job_name,
                ))

            for i, step in enumerate(steps):
                self._validate_step(step, job_name, i)

            # Matrix validation
            strategy = job_config.get("strategy", {})
            if "matrix" in strategy:
                matrix = strategy["matrix"]
                if not matrix:
                    self.warnings.append(ConversionIssue(
                        severity="warning",
                        feature="matrix",
                        message=f"Job '{job_name}' has empty matrix",
                        job_name=job_name,
                    ))

    def _validate_step(self, step: dict, job_name: str, step_idx: int):
        """Validate a single step."""
        if not isinstance(step, dict):
            self.errors.append(ConversionIssue(
                severity="error",
                feature="steps",
                message=f"Job '{job_name}' step {step_idx} is not a valid dict",
                job_name=job_name,
            ))
            return

        has_run = "run" in step
        has_uses = "uses" in step

        if not has_run and not has_uses:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="steps",
                message=f"Job '{job_name}' step {step_idx} missing 'run' or 'uses'",
                job_name=job_name,
            ))

        if has_run and has_uses:
            self.errors.append(ConversionIssue(
                severity="error",
                feature="steps",
                message=f"Job '{job_name}' step {step_idx} has both 'run' and 'uses'",
                job_name=job_name,
            ))

    def _validate_dependencies(self, jobs: dict):
        """Validate job dependency graph for cycles and missing refs."""
        job_names = set(jobs.keys())

        for job_name, job_config in jobs.items():
            if not isinstance(job_config, dict):
                continue

            needs = job_config.get("needs", [])
            if isinstance(needs, str):
                needs = [needs]

            for dep in needs:
                dep_name = dep if isinstance(dep, str) else dep.get("job", "")
                if dep_name and dep_name not in job_names:
                    self.errors.append(ConversionIssue(
                        severity="error",
                        feature="dependencies",
                        message=f"Job '{job_name}' depends on non-existent job '{dep_name}'",
                        job_name=job_name,
                    ))

        # Check for circular dependencies
        if self._has_cycle(jobs):
            self.errors.append(ConversionIssue(
                severity="error",
                feature="dependencies",
                message="Circular dependency detected in job graph",
            ))

    def _has_cycle(self, jobs: dict) -> bool:
        """Detect cycles in job dependency graph using DFS."""
        visited = set()
        rec_stack = set()

        def dfs(job_name: str) -> bool:
            visited.add(job_name)
            rec_stack.add(job_name)

            job_config = jobs.get(job_name, {})
            if not isinstance(job_config, dict):
                rec_stack.discard(job_name)
                return False

            needs = job_config.get("needs", [])
            if isinstance(needs, str):
                needs = [needs]

            for dep in needs:
                dep_name = dep if isinstance(dep, str) else dep.get("job", "")
                if not dep_name:
                    continue
                if dep_name not in visited:
                    if dfs(dep_name):
                        return True
                elif dep_name in rec_stack:
                    return True

            rec_stack.discard(job_name)
            return False

        for job_name in jobs:
            if job_name not in visited:
                if dfs(job_name):
                    return True
        return False

    def _validate_secrets(self, workflow: dict):
        """Check for secret references and ensure proper format."""
        secrets_found = set()
        workflow_str = yaml.dump(workflow, default_flow_style=False)

        import re
        # Find all secrets.XXX references
        for match in re.finditer(r'\$\{\{\s*secrets\.([A-Z_][A-Z0-9_]*)\s*\}\}', workflow_str):
            secrets_found.add(match.group(1))

        if secrets_found:
            self.warnings.append(ConversionIssue(
                severity="info",
                feature="secrets",
                message=f"Workflow references {len(secrets_found)} secrets: {', '.join(sorted(secrets_found))}",
                suggestion="Ensure these secrets are configured in GitHub repository/org settings",
            ))

    def _validate_actions(self, jobs: dict):
        """Validate action references for version pinning."""
        for job_name, job_config in jobs.items():
            if not isinstance(job_config, dict):
                continue
            for step in job_config.get("steps", []):
                if not isinstance(step, dict):
                    continue
                uses = step.get("uses", "")
                if uses and "@" not in uses:
                    self.warnings.append(ConversionIssue(
                        severity="warning",
                        feature="action_pinning",
                        message=f"Action '{uses}' in job '{job_name}' not version-pinned",
                        job_name=job_name,
                        suggestion=f"Pin action version: {uses}@v*",
                    ))

    def _run_actionlint(self, workflow: dict, name: str) -> Optional[dict]:
        """Run actionlint on the workflow if available."""
        try:
            import tempfile
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yml", delete=False, prefix=f"{name}_"
            ) as f:
                yaml.dump(workflow, f, default_flow_style=False, sort_keys=False)
                tmp_path = f.name

            proc = subprocess.run(
                ["actionlint", tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
            )

            Path(tmp_path).unlink(missing_ok=True)

            return {
                "valid": proc.returncode == 0,
                "output": proc.stdout.strip() if proc.returncode != 0 else None,
            }
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
        except Exception as e:
            logger.debug(f"actionlint failed: {e}")
            return None
