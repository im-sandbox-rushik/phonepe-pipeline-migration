"""Pipeline Converter - Pre-Migration Pipeline Conversion Framework.

Converts GitLab CI/CD pipelines to GitHub Actions workflows before
repository migration for near-zero-downtime cutover.
"""

from .converter import PipelineConverter
from .parser import GitLabCIParser
from .generator import WorkflowGenerator
from .mapper import FeatureMapper
from .analyzer import CompatibilityAnalyzer
from .workflow_validator import WorkflowValidator
from .reports import ConversionReportGenerator
from .models import (
    ConversionResult,
    ConversionIssue,
    FeatureMapping,
    FeatureSupport,
    GitLabPipeline,
    GitLabJob,
    ReadinessScore,
    RepositoryReadiness,
)

__all__ = [
    "PipelineConverter",
    "GitLabCIParser",
    "WorkflowGenerator",
    "FeatureMapper",
    "CompatibilityAnalyzer",
    "WorkflowValidator",
    "ConversionReportGenerator",
    "ConversionResult",
    "ConversionIssue",
    "FeatureMapping",
    "FeatureSupport",
    "GitLabPipeline",
    "GitLabJob",
    "ReadinessScore",
    "RepositoryReadiness",
]
