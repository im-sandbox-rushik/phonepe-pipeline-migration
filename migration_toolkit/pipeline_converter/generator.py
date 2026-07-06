"""GitHub Actions Workflow Generator.

Generates valid GitHub Actions workflow YAML from parsed GitLab CI pipelines.
Handles:
- Single workflow generation
- Reusable workflow generation
- Composite action generation
- Matrix build generation
- Scheduled workflows
- Environment protection
"""

import logging
from copy import deepcopy
from typing import Any, Optional

import yaml

from .mapper import FeatureMapper, VARIABLE_MAP
from .models import (
    ConversionIssue,
    GitLabJob,
    GitLabPipeline,
)

logger = logging.getLogger(__name__)


class WorkflowGenerator:
    """Generates GitHub Actions workflows from parsed GitLab CI pipelines."""

    def __init__(self, config: dict):
        self.config = config
        self.mapper = FeatureMapper()
        self.issues: list[ConversionIssue] = []

    def generate(self, pipeline: GitLabPipeline, repo_name: str) -> dict:
        """Generate a complete GitHub Actions workflow."""
        workflow = {
            "name": f"CI - {repo_name}",
            "on": self._generate_triggers(pipeline),
            "jobs": {},
        }

        # Add concurrency if interruptible jobs exist
        if any(j.interruptible for j in pipeline.jobs.values()):
            workflow["concurrency"] = {
                "group": "${{ github.workflow }}-${{ github.ref }}",
                "cancel-in-progress": True,
            }

        # Global env
        if pipeline.variables:
            workflow["env"] = self.mapper.map_variables(pipeline.variables)

        # Convert jobs
        for job_name, job in pipeline.jobs.items():
            safe_name = self._sanitize_name(job_name)
            gh_job = self._generate_job(job, pipeline)
            workflow["jobs"][safe_name] = gh_job

        # Resolve stage-based dependencies
        self._resolve_dependencies(workflow, pipeline)

        return workflow

    def generate_reusable_workflow(
        self, pipeline: GitLabPipeline, pattern_name: str, jobs: list[str]
    ) -> dict:
        """Generate a reusable workflow for common patterns."""
        workflow = {
            "name": f"Reusable - {pattern_name}",
            "on": {
                "workflow_call": {
                    "inputs": {},
                    "secrets": "inherit",
                },
            },
            "jobs": {},
        }

        for job_name in jobs:
            if job_name in pipeline.jobs:
                job = pipeline.jobs[job_name]
                safe_name = self._sanitize_name(job_name)
                gh_job = self._generate_job(job, pipeline)
                workflow["jobs"][safe_name] = gh_job

                # Extract inputs from variables
                for var_name, var_value in job.variables.items():
                    workflow["on"]["workflow_call"]["inputs"][var_name] = {
                        "description": f"Variable: {var_name}",
                        "required": False,
                        "type": "string",
                        "default": str(var_value) if not isinstance(var_value, dict) else "",
                    }

        return workflow

    def generate_composite_action(self, job: GitLabJob) -> dict:
        """Generate a composite action from a job's steps."""
        action = {
            "name": job.name,
            "description": f"Composite action for {job.name}",
            "inputs": {},
            "runs": {
                "using": "composite",
                "steps": [],
            },
        }

        # Add variables as inputs
        for var_name in job.variables:
            action["inputs"][var_name] = {
                "description": var_name,
                "required": False,
            }

        # Convert scripts to steps
        all_scripts = job.before_script + job.script + job.after_script
        for i, script in enumerate(all_scripts):
            action["runs"]["steps"].append({
                "name": f"Step {i + 1}",
                "shell": "bash",
                "run": script,
            })

        return action

    def generate_scheduled_workflow(
        self, pipeline: GitLabPipeline, repo_name: str, cron: str
    ) -> dict:
        """Generate a scheduled workflow."""
        workflow = self.generate(pipeline, repo_name)
        workflow["on"] = {
            "schedule": [{"cron": cron}],
            "workflow_dispatch": {},
        }
        workflow["name"] = f"Scheduled CI - {repo_name}"
        return workflow

    def _generate_triggers(self, pipeline: GitLabPipeline) -> dict:
        """Generate workflow trigger configuration."""
        triggers = {}

        # Analyze workflow rules for trigger types
        workflow_rules = pipeline.workflow.get("rules", [])
        has_schedule = False
        has_mr = False
        branches = []

        for rule in workflow_rules:
            if isinstance(rule, dict):
                condition = rule.get("if", "")
                if "schedule" in condition:
                    has_schedule = True
                if "merge_request" in condition:
                    has_mr = True
                # Extract branch filters
                if "CI_COMMIT_BRANCH" in condition:
                    import re
                    match = re.search(r'==\s*"([^"]+)"', condition)
                    if match:
                        branches.append(match.group(1))

        # Analyze job-level triggers
        for job in pipeline.jobs.values():
            if job.only:
                if isinstance(job.only, list):
                    for item in job.only:
                        if item == "schedules":
                            has_schedule = True
                        elif item == "merge_requests":
                            has_mr = True
                        elif not item.startswith("/"):
                            branches.append(item)

        # Default triggers
        if not branches:
            branches = ["main", "master", "develop"]

        triggers["push"] = {"branches": list(set(branches))}

        if has_mr or any(j.rules for j in pipeline.jobs.values()):
            triggers["pull_request"] = {
                "branches": list(set(branches[:2]))  # main, master
            }

        if has_schedule:
            triggers["schedule"] = [{"cron": "0 0 * * *"}]

        # Always allow manual trigger
        triggers["workflow_dispatch"] = {}

        return triggers

    def _generate_job(self, job: GitLabJob, pipeline: GitLabPipeline) -> dict:
        """Generate a single GitHub Actions job from a GitLab job."""
        gh_job = {}

        # Job name
        gh_job["name"] = job.name

        # Runner selection
        runs_on = self.mapper.map_runner_tags(job.tags)
        if isinstance(runs_on, list):
            gh_job["runs-on"] = runs_on
        else:
            gh_job["runs-on"] = runs_on

        # Conditions
        job_condition = self._generate_job_condition(job)
        if job_condition:
            gh_job["if"] = job_condition

        # Container
        image = job.image or pipeline.image
        if image:
            gh_job["container"] = {"image": image}
            if job.image_entrypoint:
                gh_job["container"]["options"] = (
                    f"--entrypoint {' '.join(job.image_entrypoint)}"
                )

        # Services
        services = job.services or pipeline.services
        if services:
            gh_job["services"] = {}
            for svc in services:
                svc_alias = svc.alias or svc.name.split(":")[0].split("/")[-1]
                svc_def = {"image": svc.name}
                if svc.variables:
                    svc_def["env"] = self.mapper.map_variables(svc.variables)
                gh_job["services"][svc_alias] = svc_def

        # Environment
        if job.environment:
            gh_env = self.mapper.map_environment(job.environment)
            if gh_env:
                gh_job["environment"] = gh_env

        # Timeout
        if job.timeout:
            gh_job["timeout-minutes"] = self.mapper.map_timeout(job.timeout)

        # Continue on error
        if job.allow_failure:
            gh_job["continue-on-error"] = True

        # Concurrency (resource_group)
        if job.resource_group:
            gh_job["concurrency"] = {
                "group": job.resource_group,
                "cancel-in-progress": False,
            }

        # Matrix builds
        if job.parallel:
            matrix = self._generate_matrix(job.parallel)
            if matrix:
                gh_job["strategy"] = {"matrix": matrix}

        # Environment variables
        job_vars = {}
        if job.variables:
            job_vars = self.mapper.map_variables(job.variables)
        if job_vars:
            gh_job["env"] = job_vars

        # Needs (explicit dependencies)
        if job.needs:
            gh_needs = []
            for need in job.needs:
                if isinstance(need, str):
                    gh_needs.append(self._sanitize_name(need))
                elif isinstance(need, dict):
                    gh_needs.append(self._sanitize_name(need.get("job", "")))
            if gh_needs:
                gh_job["needs"] = gh_needs

        # Steps
        gh_job["steps"] = self._generate_steps(job, pipeline)

        return gh_job

    def _generate_job_condition(self, job: GitLabJob) -> str:
        """Generate if condition for a job."""
        conditions = []

        # Manual jobs
        if job.when == "manual":
            conditions.append("github.event_name == 'workflow_dispatch'")
            self.issues.append(ConversionIssue(
                severity="info",
                feature="when:manual",
                message=f"Job '{job.name}' is manual - mapped to workflow_dispatch",
                suggestion="Consider using environment protection rules for approvals",
            ))

        # Rules-based conditions
        if job.rules:
            rule_result = self.mapper.map_rules_to_conditions(job.rules)
            if "if" in rule_result:
                conditions.append(rule_result["if"])

        if conditions:
            return " && ".join(conditions)
        return ""

    def _generate_matrix(self, parallel: Any) -> dict:
        """Generate strategy matrix from GitLab parallel config."""
        if isinstance(parallel, int):
            # Simple parallelism - no direct equivalent, use matrix with index
            return {"index": list(range(parallel))}

        if isinstance(parallel, dict) and "matrix" in parallel:
            matrix = {}
            for item in parallel["matrix"]:
                for key, values in item.items():
                    if key not in matrix:
                        matrix[key] = []
                    if isinstance(values, list):
                        matrix[key].extend(values)
                    else:
                        matrix[key].append(values)
            return matrix

        return {}

    def _generate_steps(self, job: GitLabJob, pipeline: GitLabPipeline) -> list:
        """Generate workflow steps for a job."""
        steps = []

        # Checkout
        steps.append({
            "name": "Checkout",
            "uses": "actions/checkout@v4",
        })

        # Cache
        cache = job.cache or pipeline.cache
        if cache and cache.paths:
            steps.append(self._generate_cache_step(cache))

        # Before script (global + job)
        before_scripts = []
        if pipeline.before_script and not job.before_script:
            before_scripts = pipeline.before_script
        elif job.before_script:
            before_scripts = job.before_script

        if before_scripts:
            steps.append({
                "name": "Setup",
                "run": self._join_scripts(before_scripts),
            })

        # Main script with retry support
        if job.script:
            main_step = {
                "name": f"Run {job.name}",
                "run": self._join_scripts(job.script),
            }

            if job.retry:
                retry_config = self.mapper.map_retry(job.retry)
                if retry_config:
                    main_step = {
                        "name": f"Run {job.name}",
                        "uses": retry_config["action"],
                        "with": {
                            "max_attempts": retry_config["max_attempts"],
                            "command": self._join_scripts(job.script),
                        },
                    }

            steps.append(main_step)

        # After script
        after_scripts = []
        if pipeline.after_script and not job.after_script:
            after_scripts = pipeline.after_script
        elif job.after_script:
            after_scripts = job.after_script

        if after_scripts:
            steps.append({
                "name": "Cleanup",
                "run": self._join_scripts(after_scripts),
                "if": "always()",
            })

        # Artifacts upload
        if job.artifacts and job.artifacts.paths:
            steps.append(self._generate_artifact_upload(job))

        # Artifact reports (test results, coverage, etc.)
        if job.artifacts and job.artifacts.reports:
            steps.extend(self._generate_report_steps(job))

        # Release
        if job.release:
            steps.append(self._generate_release_step(job))

        return steps

    def _generate_cache_step(self, cache) -> dict:
        """Generate cache step."""
        cache_key = cache.key or "${{ runner.os }}-cache"
        # Translate variable references in key
        cache_key = self.mapper._translate_variable_refs(cache_key)

        step = {
            "name": "Cache dependencies",
            "uses": "actions/cache@v4",
            "with": {
                "path": "\n".join(cache.paths),
                "key": cache_key,
            },
        }
        return step

    def _generate_artifact_upload(self, job: GitLabJob) -> dict:
        """Generate artifact upload step."""
        step = {
            "name": "Upload artifacts",
            "uses": "actions/upload-artifact@v4",
            "with": {
                "name": job.artifacts.name or f"{job.name}-artifacts",
                "path": "\n".join(job.artifacts.paths),
            },
        }

        if job.artifacts.expire_in:
            # Convert expire_in to retention-days
            days = self._parse_expire_in(job.artifacts.expire_in)
            if days:
                step["with"]["retention-days"] = days

        # Conditional upload
        if job.artifacts.when == "on_failure":
            step["if"] = "failure()"
        elif job.artifacts.when == "always":
            step["if"] = "always()"

        return step

    def _generate_report_steps(self, job: GitLabJob) -> list:
        """Generate steps for test/coverage reports."""
        steps = []
        reports = job.artifacts.reports

        if "junit" in reports:
            junit_path = reports["junit"]
            if isinstance(junit_path, list):
                junit_path = "\n".join(junit_path)
            steps.append({
                "name": "Publish Test Results",
                "uses": "dorny/test-reporter@v1",
                "if": "always()",
                "with": {
                    "name": f"{job.name} Tests",
                    "path": junit_path,
                    "reporter": "java-junit",
                },
            })

        if "coverage_report" in reports:
            cov = reports["coverage_report"]
            if isinstance(cov, dict):
                steps.append({
                    "name": "Upload Coverage",
                    "uses": "actions/upload-artifact@v4",
                    "with": {
                        "name": f"{job.name}-coverage",
                        "path": cov.get("path", "coverage/"),
                    },
                })

        if "cobertura" in reports:
            steps.append({
                "name": "Upload Coverage Report",
                "uses": "actions/upload-artifact@v4",
                "with": {
                    "name": f"{job.name}-cobertura",
                    "path": reports["cobertura"],
                },
            })

        return steps

    def _generate_release_step(self, job: GitLabJob) -> dict:
        """Generate release creation step."""
        release = job.release
        return {
            "name": "Create Release",
            "uses": "softprops/action-gh-release@v2",
            "with": {
                "tag_name": self.mapper._translate_variable_refs(
                    release.get("tag_name", "${{ github.ref_name }}")
                ),
                "name": release.get("name", "${{ github.ref_name }}"),
                "body": release.get("description", ""),
                "draft": False,
                "prerelease": False,
            },
            "env": {
                "GITHUB_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
            },
        }

    def _resolve_dependencies(self, workflow: dict, pipeline: GitLabPipeline):
        """Resolve stage-based job dependencies when needs is not explicit."""
        stages = pipeline.stages
        if not stages:
            return

        jobs_by_stage: dict[str, list[str]] = {}
        for job_name, job in pipeline.jobs.items():
            safe_name = self._sanitize_name(job_name)
            stage = job.stage
            if stage not in jobs_by_stage:
                jobs_by_stage[stage] = []
            jobs_by_stage[stage].append(safe_name)

        # Add implicit needs based on stage ordering
        for job_name, job in pipeline.jobs.items():
            safe_name = self._sanitize_name(job_name)
            if safe_name not in workflow["jobs"]:
                continue
            gh_job = workflow["jobs"][safe_name]

            # Skip if explicit needs already set
            if "needs" in gh_job:
                continue

            stage = job.stage
            if stage in stages:
                stage_idx = stages.index(stage)
                if stage_idx > 0:
                    prev_stage = stages[stage_idx - 1]
                    prev_jobs = jobs_by_stage.get(prev_stage, [])
                    if prev_jobs:
                        gh_job["needs"] = prev_jobs

    def _join_scripts(self, scripts: list) -> str:
        """Join script lines with newline, translating variables."""
        translated = []
        for script in scripts:
            translated.append(self.mapper._translate_variable_refs(str(script)))
        return "\n".join(translated)

    def _sanitize_name(self, name: str) -> str:
        """Sanitize job name for GitHub Actions (alphanumeric, -, _)."""
        import re
        sanitized = re.sub(r'[^a-zA-Z0-9_-]', '-', name)
        sanitized = re.sub(r'-+', '-', sanitized)
        return sanitized.strip('-')

    def _parse_expire_in(self, expire_in: str) -> Optional[int]:
        """Parse GitLab expire_in to days."""
        import re
        if not expire_in:
            return None

        total_days = 0
        weeks = re.search(r'(\d+)\s*w', expire_in)
        days = re.search(r'(\d+)\s*d', expire_in)
        hours = re.search(r'(\d+)\s*h', expire_in)

        if weeks:
            total_days += int(weeks.group(1)) * 7
        if days:
            total_days += int(days.group(1))
        if hours:
            total_days += max(1, int(hours.group(1)) // 24)

        if not weeks and not days and not hours:
            # Try plain number as days
            try:
                total_days = int(expire_in)
            except ValueError:
                return None

        return min(total_days, 90)  # GitHub max is 90 days
