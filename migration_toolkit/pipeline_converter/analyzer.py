"""Compatibility Analyzer.

Analyzes GitLab CI pipelines for compatibility with GitHub Actions
and identifies features that need manual intervention.
"""

import logging
from typing import Optional

from .models import (
    ConversionIssue,
    FeatureMapping,
    FeatureSupport,
    GitLabPipeline,
    ReadinessScore,
    RepositoryReadiness,
)
from .mapper import FEATURE_MATRIX

logger = logging.getLogger(__name__)


# Known challenges and their impact
CHALLENGES = {
    "dind": {
        "description": "Docker-in-Docker / privileged containers",
        "impact": "high",
        "mitigation": "Use docker/build-push-action or configure self-hosted runner with Docker",
    },
    "multi_project": {
        "description": "Multi-project pipeline triggers",
        "impact": "high",
        "mitigation": "Use repository_dispatch or workflow_dispatch events",
    },
    "dynamic_pipelines": {
        "description": "Dynamic child pipeline generation",
        "impact": "high",
        "mitigation": "Use dynamic matrix generation or reusable workflows",
    },
    "custom_executor": {
        "description": "Custom GitLab runner executor",
        "impact": "high",
        "mitigation": "Configure equivalent self-hosted runner",
    },
    "package_registry": {
        "description": "GitLab Package Registry authentication",
        "impact": "medium",
        "mitigation": "Migrate to GitHub Packages or configure registry auth secrets",
    },
    "monorepo": {
        "description": "Large monorepo with path-based triggers",
        "impact": "medium",
        "mitigation": "Use paths filter in workflow triggers and dorny/paths-filter action",
    },
    "protected_vars": {
        "description": "Protected/masked CI variables",
        "impact": "medium",
        "mitigation": "Migrate to GitHub Secrets with environment protection",
    },
    "review_apps": {
        "description": "Review Apps / dynamic environments",
        "impact": "medium",
        "mitigation": "Use GitHub Deployments API with custom cleanup",
    },
    "artifacts_cross_pipeline": {
        "description": "Cross-pipeline artifact dependencies",
        "impact": "medium",
        "mitigation": "Use actions/download-artifact with run-id or external storage",
    },
    "environment_approvals": {
        "description": "Environment-based deployment approvals",
        "impact": "low",
        "mitigation": "GitHub native environment protection rules",
    },
}


class CompatibilityAnalyzer:
    """Analyzes pipeline compatibility with GitHub Actions."""

    def __init__(self):
        self.issues: list[ConversionIssue] = []

    def analyze(self, pipeline: GitLabPipeline, repo_name: str) -> RepositoryReadiness:
        """Perform full compatibility analysis of a pipeline."""
        self.issues = []

        readiness = RepositoryReadiness(repo_name=repo_name)
        readiness.total_jobs = len(pipeline.jobs)

        # Analyze each job
        for job_name, job in pipeline.jobs.items():
            job_issues = self._analyze_job(job)
            if not job_issues:
                readiness.converted_jobs += 1
            elif all(i.severity != "error" for i in job_issues):
                readiness.partial_jobs += 1
            else:
                readiness.failed_jobs += 1
            self.issues.extend(job_issues)

        # Analyze pipeline-level features
        self._analyze_pipeline_level(pipeline)

        # Collect unsupported features
        readiness.unsupported_features = [
            i.feature for i in self.issues if i.severity == "error"
        ]

        # Collect manual steps
        readiness.manual_steps = [
            i.message for i in self.issues
            if i.severity == "warning" and i.suggestion
        ]

        # Determine blockers
        readiness.blockers = [
            i.message for i in self.issues if i.severity == "error"
        ]

        # Calculate readiness score
        readiness.score = self._calculate_score(readiness)

        # Estimate effort
        readiness.estimated_effort = self._estimate_effort(readiness)

        return readiness

    def _analyze_job(self, job) -> list[ConversionIssue]:
        """Analyze a single job for compatibility issues."""
        issues = []

        # Check for trigger (child/multi-project pipelines)
        if job.trigger:
            if isinstance(job.trigger, dict):
                if "include" in job.trigger:
                    issues.append(ConversionIssue(
                        severity="error",
                        feature="dynamic_pipelines",
                        message=f"Job '{job.name}' uses dynamic child pipeline",
                        job_name=job.name,
                        suggestion=CHALLENGES["dynamic_pipelines"]["mitigation"],
                    ))
                elif "project" in job.trigger:
                    issues.append(ConversionIssue(
                        severity="warning",
                        feature="multi_project",
                        message=f"Job '{job.name}' triggers another project",
                        job_name=job.name,
                        suggestion=CHALLENGES["multi_project"]["mitigation"],
                    ))
            elif isinstance(job.trigger, str):
                issues.append(ConversionIssue(
                    severity="warning",
                    feature="multi_project",
                    message=f"Job '{job.name}' triggers project '{job.trigger}'",
                    job_name=job.name,
                    suggestion=CHALLENGES["multi_project"]["mitigation"],
                ))

        # Check for Docker-in-Docker
        for svc in job.services:
            if "dind" in svc.name or "docker" in svc.name:
                issues.append(ConversionIssue(
                    severity="warning",
                    feature="dind",
                    message=f"Job '{job.name}' uses Docker-in-Docker service",
                    job_name=job.name,
                    suggestion=CHALLENGES["dind"]["mitigation"],
                ))

        # Check for complex rules
        if len(job.rules) > 3:
            issues.append(ConversionIssue(
                severity="info",
                feature="complex_rules",
                message=f"Job '{job.name}' has {len(job.rules)} rules - verify conversion",
                job_name=job.name,
                suggestion="Review generated conditions for correctness",
            ))

        # Check for manual approvals
        if job.when == "manual" and job.environment:
            issues.append(ConversionIssue(
                severity="info",
                feature="manual_approval",
                message=f"Job '{job.name}' is manual with environment",
                job_name=job.name,
                suggestion="Configure environment protection rules in GitHub",
            ))

        # Check for unsupported retry conditions
        if isinstance(job.retry, dict) and "when" in job.retry:
            issues.append(ConversionIssue(
                severity="warning",
                feature="retry_conditions",
                message=f"Job '{job.name}' has conditional retry (when: {job.retry['when']})",
                job_name=job.name,
                suggestion="GitHub Actions doesn't support conditional retry natively",
            ))

        # Check runner tags for custom executors
        custom_tags = [t for t in job.tags if t not in (
            "docker", "linux", "windows", "macos", "kubernetes", "k8s",
            "shared", "large", "xlarge", "gpu"
        )]
        if custom_tags:
            issues.append(ConversionIssue(
                severity="info",
                feature="custom_runner_tags",
                message=f"Job '{job.name}' needs custom runner: {custom_tags}",
                job_name=job.name,
                suggestion=f"Ensure self-hosted runner has labels: {custom_tags}",
            ))

        # Check for scripts referencing GitLab-specific features
        all_scripts = job.before_script + job.script + job.after_script
        for script in all_scripts:
            script_str = str(script)
            if "gitlab-runner" in script_str.lower():
                issues.append(ConversionIssue(
                    severity="warning",
                    feature="gitlab_runner_cli",
                    message=f"Job '{job.name}' references gitlab-runner CLI",
                    job_name=job.name,
                    suggestion="Replace with equivalent GitHub Actions runner commands",
                ))
            if "$CI_JOB_TOKEN" in script_str and "registry" in script_str.lower():
                issues.append(ConversionIssue(
                    severity="info",
                    feature="package_registry",
                    message=f"Job '{job.name}' accesses package registry",
                    job_name=job.name,
                    suggestion=CHALLENGES["package_registry"]["mitigation"],
                ))

        return issues

    def _analyze_pipeline_level(self, pipeline: GitLabPipeline):
        """Analyze pipeline-level compatibility issues."""
        # Include directives
        if pipeline.include:
            includes = pipeline.include
            if isinstance(includes, str):
                includes = [includes]
            elif isinstance(includes, dict):
                includes = [includes]

            for inc in includes:
                if isinstance(inc, dict):
                    if "template" in inc:
                        self.issues.append(ConversionIssue(
                            severity="warning",
                            feature="include_template",
                            message=f"GitLab template include: {inc['template']}",
                            suggestion="Find equivalent GitHub starter workflow or action",
                        ))
                    if "project" in inc:
                        self.issues.append(ConversionIssue(
                            severity="info",
                            feature="include_project",
                            message=f"Cross-project include: {inc['project']}",
                            suggestion="Convert to org-level reusable workflow",
                        ))

        # Workflow rules complexity
        workflow_rules = pipeline.workflow.get("rules", [])
        if len(workflow_rules) > 5:
            self.issues.append(ConversionIssue(
                severity="warning",
                feature="complex_workflow_rules",
                message=f"Complex workflow rules ({len(workflow_rules)} rules)",
                suggestion="Simplify trigger conditions or split into multiple workflows",
            ))

    def _calculate_score(self, readiness: RepositoryReadiness) -> ReadinessScore:
        """Calculate overall readiness score."""
        if readiness.total_jobs == 0:
            return ReadinessScore.MANUAL_INTERVENTION

        converted_ratio = readiness.converted_jobs / readiness.total_jobs
        partial_ratio = readiness.partial_jobs / readiness.total_jobs

        if converted_ratio >= 0.9 and not readiness.blockers:
            return ReadinessScore.FULLY_AUTOMATED
        elif (converted_ratio + partial_ratio) >= 0.7:
            return ReadinessScore.PARTIALLY_AUTOMATED
        else:
            return ReadinessScore.MANUAL_INTERVENTION

    def _estimate_effort(self, readiness: RepositoryReadiness) -> str:
        """Estimate manual effort required."""
        if readiness.score == ReadinessScore.FULLY_AUTOMATED:
            return "< 1 hour (review only)"
        elif readiness.score == ReadinessScore.PARTIALLY_AUTOMATED:
            manual_items = len(readiness.manual_steps) + len(readiness.blockers)
            if manual_items <= 3:
                return "1-4 hours"
            else:
                return "4-8 hours"
        else:
            return "8+ hours (significant manual work)"

    def get_feature_report(self, pipeline: GitLabPipeline) -> list[dict]:
        """Generate feature usage report for a pipeline."""
        features_used = []

        for job in pipeline.jobs.values():
            if job.services:
                features_used.append("services")
            if job.artifacts:
                features_used.append("artifacts")
            if job.cache:
                features_used.append("cache")
            if job.environment:
                features_used.append("environment")
            if job.rules:
                features_used.append("rules")
            if job.only or job.except_:
                features_used.append("only/except")
            if job.parallel:
                features_used.append("matrix")
            if job.trigger:
                features_used.append("child_pipelines")
            if job.needs:
                features_used.append("needs")
            if job.when == "manual":
                features_used.append("manual_approval")
            if job.release:
                features_used.append("release")
            if job.retry:
                features_used.append("retry")
            if job.resource_group:
                features_used.append("resource_group")
            if job.interruptible:
                features_used.append("interruptible")

        # Deduplicate and get support info
        report = []
        seen = set()
        for feature in features_used:
            if feature in seen:
                continue
            seen.add(feature)
            mapping = FEATURE_MATRIX.get(feature)
            if mapping:
                report.append({
                    "feature": mapping.gitlab_feature,
                    "github_equivalent": mapping.github_equivalent,
                    "support": mapping.support.value,
                    "notes": mapping.notes,
                })

        return report

    def get_challenges(self, pipeline: GitLabPipeline) -> list[dict]:
        """Identify challenges for a specific pipeline."""
        challenges = []

        for job in pipeline.jobs.values():
            # DinD
            for svc in job.services:
                if "dind" in svc.name or "docker" in svc.name:
                    if "dind" not in [c.get("id") for c in challenges]:
                        challenges.append({
                            "id": "dind",
                            **CHALLENGES["dind"],
                        })

            # Multi-project
            if job.trigger and isinstance(job.trigger, (str, dict)):
                if "multi_project" not in [c.get("id") for c in challenges]:
                    challenges.append({
                        "id": "multi_project",
                        **CHALLENGES["multi_project"],
                    })

        # Large pipeline (monorepo indicator)
        if len(pipeline.jobs) > 20:
            challenges.append({
                "id": "monorepo",
                **CHALLENGES["monorepo"],
            })

        return challenges
