"""Pipeline Converter - Pre-Migration Pipeline Conversion Framework.

Converts GitLab CI/CD pipelines to GitHub Actions workflows before
repository migration, enabling near-zero-downtime cutover.

Architecture:
    GitLabCIParser → FeatureMapper → WorkflowGenerator → WorkflowValidator
                                                       → CompatibilityAnalyzer
                                                       → ConversionReportGenerator

Usage:
    converter = PipelineConverter(config)
    result = converter.convert("repo-name")
    results = converter.convert_all()
    converter.generate_reports()
"""

import logging
from pathlib import Path

import yaml
import gitlab

from .parser import GitLabCIParser
from .generator import WorkflowGenerator
from .analyzer import CompatibilityAnalyzer
from .workflow_validator import WorkflowValidator
from .reports import ConversionReportGenerator
from .mapper import FeatureMapper
from .models import (
    ConversionIssue,
    ConversionResult,
    ReadinessScore,
    RepositoryReadiness,
)

logger = logging.getLogger(__name__)


class PipelineConverter:
    """Orchestrates the full GitLab CI → GitHub Actions conversion pipeline.

    Workflow:
    1. Parse .gitlab-ci.yml (with includes, templates, extends resolution)
    2. Analyze compatibility and identify unsupported features
    3. Generate GitHub Actions workflow YAML
    4. Generate reusable workflows for common patterns
    5. Validate generated workflows
    6. Score repository readiness
    7. Generate comprehensive reports
    """

    def __init__(self, config: dict):
        self.config = config
        self.gl = gitlab.Gitlab(
            config["gitlab"]["url"],
            private_token=config["gitlab"]["private_token"],
        )
        self.parser = GitLabCIParser(config)
        self.generator = WorkflowGenerator(config)
        self.analyzer = CompatibilityAnalyzer()
        self.validator = WorkflowValidator()
        self.report_generator = ConversionReportGenerator(
            config.get("reporting", {}).get(
                "pipeline_output_dir", "./reports/pipeline_conversion"
            )
        )
        self.mapper = FeatureMapper()

        # Store results for batch reporting
        self._results: list[ConversionResult] = []
        self._readiness: list[RepositoryReadiness] = []

        # Output configuration
        pipeline_config = config.get("pipeline_conversion", {})
        self.output_dir = Path(
            pipeline_config.get("output_dir", "./converted_workflows")
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.enable_reusable = pipeline_config.get("generate_reusable_workflows", True)
        self.enable_validation = pipeline_config.get("validate_workflows", True)

    def convert(self, repo_name: str, output_dir: str = None) -> ConversionResult:
        """Convert a single repository's GitLab CI pipeline to GitHub Actions.

        Args:
            repo_name: Name of the repository to convert.
            output_dir: Override output directory for workflow files.

        Returns:
            ConversionResult with workflow, issues, and readiness score.
        """
        result = ConversionResult(repo_name=repo_name, success=False)

        # Step 1: Parse GitLab CI configuration
        logger.info(f"[{repo_name}] Parsing .gitlab-ci.yml...")
        pipeline = self.parser.parse(repo_name)
        if not pipeline:
            result.error = f"No .gitlab-ci.yml found for {repo_name}"
            logger.warning(f"[{repo_name}] {result.error}")
            self._results.append(result)
            return result

        result.source_pipeline = pipeline

        # Step 2: Analyze compatibility
        logger.info(f"[{repo_name}] Analyzing compatibility...")
        readiness = self.analyzer.analyze(pipeline, repo_name)
        result.readiness_score = readiness.score
        result.issues.extend(self.analyzer.issues)

        # Collect feature mappings
        feature_report = self.analyzer.get_feature_report(pipeline)
        for fr in feature_report:
            from .models import FeatureMapping, FeatureSupport
            result.feature_mappings.append(FeatureMapping(
                gitlab_feature=fr["feature"],
                github_equivalent=fr["github_equivalent"],
                support=FeatureSupport(fr["support"]),
                notes=fr.get("notes", ""),
            ))

        # Collect unsupported features
        result.unsupported_features = [
            i.feature for i in result.issues if i.severity == "error"
        ]

        # Collect manual interventions
        result.manual_interventions = [
            i for i in result.issues
            if i.severity in ("warning", "error") and i.suggestion
        ]

        # Step 3: Generate GitHub Actions workflow
        logger.info(f"[{repo_name}] Generating GitHub Actions workflow...")
        try:
            workflow = self.generator.generate(pipeline, repo_name)
            result.workflow = workflow
            result.issues.extend(self.generator.issues)
        except Exception as e:
            result.error = f"Generation failed: {e}"
            logger.error(f"[{repo_name}] {result.error}")
            self._results.append(result)
            self._readiness.append(readiness)
            return result

        # Step 4: Generate reusable workflows if enabled
        if self.enable_reusable:
            reusable = self._detect_reusable_patterns(pipeline, repo_name)
            result.reusable_workflows = reusable

        # Step 5: Validate generated workflow
        if self.enable_validation:
            logger.info(f"[{repo_name}] Validating workflow...")
            validation = self.validator.validate(workflow, repo_name)
            result.validation_result = validation
            result.issues.extend(self.validator.errors)
            result.issues.extend(self.validator.warnings)

        # Step 6: Write output files
        out_dir = Path(output_dir) if output_dir else self.output_dir / repo_name
        out_dir.mkdir(parents=True, exist_ok=True)

        # Main workflow
        workflow_dir = out_dir / ".github" / "workflows"
        workflow_dir.mkdir(parents=True, exist_ok=True)
        main_workflow_file = workflow_dir / "ci.yml"
        with open(main_workflow_file, "w") as f:
            yaml.dump(workflow, f, default_flow_style=False, sort_keys=False)
        result.output_files.append(str(main_workflow_file))

        # Reusable workflows
        for i, reusable_wf in enumerate(result.reusable_workflows):
            reusable_file = workflow_dir / f"reusable-{i + 1}.yml"
            with open(reusable_file, "w") as f:
                yaml.dump(reusable_wf, f, default_flow_style=False, sort_keys=False)
            result.output_files.append(str(reusable_file))

        result.success = True
        logger.info(
            f"[{repo_name}] Conversion complete: "
            f"{readiness.score.value} | "
            f"{len(workflow.get('jobs', {}))} jobs | "
            f"{len(result.issues)} issues"
        )

        self._results.append(result)
        self._readiness.append(readiness)
        return result

    def convert_from_content(
        self, content: str, repo_name: str = "unnamed"
    ) -> ConversionResult:
        """Convert a pipeline from raw YAML content (no GitLab API needed).

        Useful for testing or converting pipelines from local files.
        """
        result = ConversionResult(repo_name=repo_name, success=False)

        pipeline = self.parser.parse_from_content(content)
        if not pipeline:
            result.error = "Failed to parse YAML content"
            return result

        result.source_pipeline = pipeline

        # Analyze
        readiness = self.analyzer.analyze(pipeline, repo_name)
        result.readiness_score = readiness.score
        result.issues.extend(self.analyzer.issues)

        # Generate
        try:
            workflow = self.generator.generate(pipeline, repo_name)
            result.workflow = workflow
            result.issues.extend(self.generator.issues)
        except Exception as e:
            result.error = f"Generation failed: {e}"
            return result

        # Validate
        if self.enable_validation:
            validation = self.validator.validate(workflow, repo_name)
            result.validation_result = validation

        result.success = True
        self._results.append(result)
        self._readiness.append(readiness)
        return result

    def convert_all(self) -> list[ConversionResult]:
        """Convert all repositories' pipelines across configured groups."""
        results = []
        groups = self.config["gitlab"].get("groups", [])

        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(all=True)
                logger.info(
                    f"Converting pipelines for {len(projects)} projects "
                    f"in group '{group_name}'..."
                )
                for project in projects:
                    result = self.convert(project.path)
                    results.append(result)
            except Exception as e:
                logger.error(f"Failed for group '{group_name}': {e}")

        return results

    def generate_reports(self) -> dict:
        """Generate comprehensive reports from all conversion results."""
        if not self._results:
            logger.warning("No conversion results to report on")
            return {}

        reports = self.report_generator.generate_all_reports(
            self._results, self._readiness
        )
        logger.info(f"Reports generated: {list(reports.keys())}")
        return reports

    def get_readiness_summary(self) -> dict:
        """Get a summary of readiness across all converted repos."""
        total = len(self._readiness)
        if not total:
            return {"total": 0}

        return {
            "total": total,
            "fully_automated": sum(
                1 for r in self._readiness
                if r.score == ReadinessScore.FULLY_AUTOMATED
            ),
            "partially_automated": sum(
                1 for r in self._readiness
                if r.score == ReadinessScore.PARTIALLY_AUTOMATED
            ),
            "manual_required": sum(
                1 for r in self._readiness
                if r.score == ReadinessScore.MANUAL_INTERVENTION
            ),
            "repositories": [
                {
                    "name": r.repo_name,
                    "score": r.score.value,
                    "jobs": f"{r.converted_jobs}/{r.total_jobs}",
                    "effort": r.estimated_effort,
                }
                for r in self._readiness
            ],
        }

    def _detect_reusable_patterns(self, pipeline, repo_name: str) -> list[dict]:
        """Detect common patterns and generate reusable workflows."""
        reusable = []

        # Group jobs by common image/setup
        image_groups: dict[str, list[str]] = {}
        for job_name, job in pipeline.jobs.items():
            if job.image:
                key = job.image
                if key not in image_groups:
                    image_groups[key] = []
                image_groups[key].append(job_name)

        # Generate reusable workflow for groups with 3+ jobs sharing an image
        for image, job_names in image_groups.items():
            if len(job_names) >= 3:
                pattern_name = image.split(":")[0].split("/")[-1]
                reusable_wf = self.generator.generate_reusable_workflow(
                    pipeline, f"{pattern_name}-jobs", job_names[:5]
                )
                reusable.append(reusable_wf)

        return reusable

    # --- Cutover Support Methods ---

    def prepare_cutover(self, repo_name: str) -> dict:
        """Prepare workflow files for cutover (commit to .github/workflows).

        Returns the file paths ready to be committed during repo migration.
        """
        result = None
        for r in self._results:
            if r.repo_name == repo_name:
                result = r
                break

        if not result or not result.success:
            return {
                "ready": False,
                "error": f"No successful conversion for {repo_name}",
            }

        return {
            "ready": True,
            "repo": repo_name,
            "readiness_score": result.readiness_score.value,
            "workflow_files": result.output_files,
            "issues_count": len(result.issues),
            "manual_steps": [
                i.message for i in result.manual_interventions
            ],
        }

    def validate_post_cutover(self, repo_name: str, github_repo) -> dict:
        """Validate workflows after cutover by checking GitHub repo."""
        try:
            workflows_dir = github_repo.get_contents(".github/workflows")
            workflow_files = [f.name for f in workflows_dir]

            return {
                "repo": repo_name,
                "workflows_present": len(workflow_files) > 0,
                "workflow_files": workflow_files,
                "actions_enabled": True,  # Would check via API
            }
        except Exception as e:
            return {
                "repo": repo_name,
                "workflows_present": False,
                "error": str(e),
            }
