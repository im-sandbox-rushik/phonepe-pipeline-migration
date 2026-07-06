"""Data models for pipeline conversion."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class ReadinessScore(Enum):
    FULLY_AUTOMATED = "Fully Automated"
    PARTIALLY_AUTOMATED = "Partially Automated"
    MANUAL_INTERVENTION = "Manual Intervention Required"


class FeatureSupport(Enum):
    FULL = "full"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    MANUAL = "manual"


@dataclass
class GitLabVariable:
    key: str
    value: str
    description: str = ""
    protected: bool = False
    masked: bool = False
    expand: bool = True


@dataclass
class GitLabRule:
    condition: str = ""
    changes: list = field(default_factory=list)
    exists: list = field(default_factory=list)
    when: str = "on_success"
    allow_failure: bool = False
    variables: dict = field(default_factory=dict)


@dataclass
class GitLabArtifact:
    paths: list = field(default_factory=list)
    reports: dict = field(default_factory=dict)
    expire_in: str = ""
    when: str = "on_success"
    name: str = ""
    untracked: bool = False
    exclude: list = field(default_factory=list)


@dataclass
class GitLabCache:
    key: str = ""
    paths: list = field(default_factory=list)
    policy: str = "pull-push"
    untracked: bool = False
    when: str = "on_success"


@dataclass
class GitLabService:
    name: str = ""
    alias: str = ""
    entrypoint: list = field(default_factory=list)
    command: list = field(default_factory=list)
    variables: dict = field(default_factory=dict)


@dataclass
class GitLabEnvironment:
    name: str = ""
    url: str = ""
    on_stop: str = ""
    action: str = "start"
    auto_stop_in: str = ""
    kubernetes: dict = field(default_factory=dict)


@dataclass
class GitLabJob:
    name: str = ""
    stage: str = "test"
    script: list = field(default_factory=list)
    before_script: list = field(default_factory=list)
    after_script: list = field(default_factory=list)
    image: str = ""
    image_entrypoint: list = field(default_factory=list)
    services: list = field(default_factory=list)
    variables: dict = field(default_factory=dict)
    rules: list = field(default_factory=list)
    only: Any = None
    except_: Any = None
    needs: list = field(default_factory=list)
    dependencies: list = field(default_factory=list)
    artifacts: Optional[GitLabArtifact] = None
    cache: Optional[GitLabCache] = None
    environment: Optional[GitLabEnvironment] = None
    tags: list = field(default_factory=list)
    when: str = "on_success"
    allow_failure: bool = False
    timeout: str = ""
    retry: Any = None
    parallel: Any = None
    trigger: Any = None
    resource_group: str = ""
    interruptible: bool = False
    extends: Any = None
    inherit: dict = field(default_factory=dict)
    release: dict = field(default_factory=dict)


@dataclass
class GitLabPipeline:
    stages: list = field(default_factory=list)
    variables: dict = field(default_factory=dict)
    default: dict = field(default_factory=dict)
    workflow: dict = field(default_factory=dict)
    include: list = field(default_factory=list)
    jobs: dict = field(default_factory=dict)
    image: str = ""
    services: list = field(default_factory=list)
    cache: Optional[GitLabCache] = None
    before_script: list = field(default_factory=list)
    after_script: list = field(default_factory=list)


@dataclass
class ConversionIssue:
    severity: str  # "error", "warning", "info"
    feature: str
    message: str
    job_name: str = ""
    suggestion: str = ""


@dataclass
class FeatureMapping:
    gitlab_feature: str
    github_equivalent: str
    support: FeatureSupport
    notes: str = ""
    conversion_method: str = ""


@dataclass
class ConversionResult:
    repo_name: str
    success: bool
    workflow: dict = field(default_factory=dict)
    reusable_workflows: list = field(default_factory=list)
    composite_actions: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    feature_mappings: list = field(default_factory=list)
    unsupported_features: list = field(default_factory=list)
    manual_interventions: list = field(default_factory=list)
    readiness_score: ReadinessScore = ReadinessScore.MANUAL_INTERVENTION
    validation_result: dict = field(default_factory=dict)
    output_files: list = field(default_factory=list)
    source_pipeline: Optional[GitLabPipeline] = None
    error: str = ""


@dataclass
class RepositoryReadiness:
    repo_name: str
    score: ReadinessScore = ReadinessScore.MANUAL_INTERVENTION
    total_jobs: int = 0
    converted_jobs: int = 0
    partial_jobs: int = 0
    failed_jobs: int = 0
    unsupported_features: list = field(default_factory=list)
    manual_steps: list = field(default_factory=list)
    estimated_effort: str = ""
    blockers: list = field(default_factory=list)
