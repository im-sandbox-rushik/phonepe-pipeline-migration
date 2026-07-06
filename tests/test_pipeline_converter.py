"""Tests for the pipeline conversion framework."""

import pytest
import yaml

from migration_toolkit.pipeline_converter.parser import GitLabCIParser
from migration_toolkit.pipeline_converter.generator import WorkflowGenerator
from migration_toolkit.pipeline_converter.mapper import FeatureMapper, VARIABLE_MAP
from migration_toolkit.pipeline_converter.analyzer import CompatibilityAnalyzer
from migration_toolkit.pipeline_converter.workflow_validator import WorkflowValidator
from migration_toolkit.pipeline_converter.models import (
    ConversionResult,
    GitLabJob,
    GitLabPipeline,
    GitLabArtifact,
    GitLabCache,
    GitLabEnvironment,
    GitLabService,
    ReadinessScore,
    RepositoryReadiness,
    FeatureSupport,
)


# --- Sample GitLab CI configurations for testing ---

SIMPLE_PIPELINE = """
stages:
  - build
  - test
  - deploy

variables:
  DOCKER_IMAGE: python:3.11

build:
  stage: build
  image: python:3.11
  script:
    - pip install -r requirements.txt
    - python setup.py build
  artifacts:
    paths:
      - dist/
    expire_in: 1 week

test:
  stage: test
  image: python:3.11
  services:
    - postgres:15
  script:
    - pytest tests/ --jov-xml=report.xml
  artifacts:
    reports:
      junit: report.xml
  cache:
    key: pip-cache
    paths:
      - .pip/

deploy:
  stage: deploy
  script:
    - deploy.sh
  environment:
    name: production
    url: https://app.example.com
  when: manual
  only:
    - main
"""

COMPLEX_PIPELINE = """
stages:
  - lint
  - build
  - test
  - security
  - deploy

variables:
  CI_REGISTRY_IMAGE: registry.example.com/app
  DOCKER_HOST: tcp://docker:2375

default:
  image: python:3.11
  before_script:
    - pip install --upgrade pip
  retry:
    max: 2

include:
  - template: Security/SAST.gitlab-ci.yml
  - project: shared/ci-templates
    file: /templates/docker-build.yml
    ref: main

.deploy_template:
  script:
    - helm upgrade --install $APP_NAME ./chart
  tags:
    - kubernetes

lint:
  stage: lint
  script:
    - ruff check .
    - mypy src/
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH

build:
  stage: build
  image: docker:24
  services:
    - name: docker:24-dind
      alias: docker
  script:
    - docker build -t $CI_REGISTRY_IMAGE:$CI_COMMIT_SHA .
    - docker push $CI_REGISTRY_IMAGE:$CI_COMMIT_SHA
  variables:
    DOCKER_TLS_CERTDIR: ""

test:
  stage: test
  parallel:
    matrix:
      - PYTHON_VERSION: ["3.10", "3.11", "3.12"]
        DB: ["postgres", "mysql"]
  image: python:$PYTHON_VERSION
  services:
    - name: postgres:15
      alias: db
  script:
    - pytest tests/ -n auto
  artifacts:
    paths:
      - coverage/
    reports:
      coverage_report:
        coverage_format: cobertura
        path: coverage/cobertura.xml

security-scan:
  stage: security
  needs:
    - build
  script:
    - trivy image $CI_REGISTRY_IMAGE:$CI_COMMIT_SHA
  allow_failure: true

deploy-staging:
  extends: .deploy_template
  stage: deploy
  environment:
    name: staging
    url: https://staging.example.com
  needs:
    - test
    - security-scan
  rules:
    - if: $CI_COMMIT_BRANCH == "develop"

deploy-production:
  extends: .deploy_template
  stage: deploy
  environment:
    name: production
    url: https://app.example.com
  when: manual
  needs:
    - deploy-staging
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  resource_group: production
"""

TRIGGER_PIPELINE = """
stages:
  - build
  - downstream

build:
  stage: build
  script:
    - make build

trigger-downstream:
  stage: downstream
  trigger:
    project: team/downstream-service
    branch: main
  needs:
    - build

generate-config:
  stage: downstream
  trigger:
    include:
      - artifact: generated-ci.yml
        job: build
    strategy: depend
"""


# --- Test fixtures ---

@pytest.fixture
def config():
    return {
        "gitlab": {
            "url": "https://gitlab.com",
            "private_token": "test-token",
            "groups": ["test-group"],
        },
        "github": {
            "url": "https://github.com",
            "token": "test-token",
            "organization": "test-org",
        },
        "pipeline_conversion": {
            "output_dir": "./test_output",
            "generate_reusable_workflows": True,
            "validate_workflows": True,
        },
    }


@pytest.fixture
def parser(config):
    return GitLabCIParser(config)


@pytest.fixture
def generator(config):
    return WorkflowGenerator(config)


@pytest.fixture
def mapper():
    return FeatureMapper()


@pytest.fixture
def analyzer():
    return CompatibilityAnalyzer()


@pytest.fixture
def validator():
    return WorkflowValidator()


@pytest.fixture
def simple_pipeline(parser):
    return parser.parse_from_content(SIMPLE_PIPELINE)


@pytest.fixture
def complex_pipeline(parser):
    return parser.parse_from_content(COMPLEX_PIPELINE)


# --- Parser Tests ---

class TestGitLabCIParser:
    def test_parse_simple_pipeline(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        assert pipeline is not None
        assert pipeline.stages == ["build", "test", "deploy"]
        assert len(pipeline.jobs) == 3
        assert "build" in pipeline.jobs
        assert "test" in pipeline.jobs
        assert "deploy" in pipeline.jobs

    def test_parse_variables(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        assert "DOCKER_IMAGE" in pipeline.variables

    def test_parse_job_details(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        build_job = pipeline.jobs["build"]
        assert build_job.stage == "build"
        assert build_job.image == "python:3.11"
        assert len(build_job.script) == 2
        assert build_job.artifacts is not None
        assert "dist/" in build_job.artifacts.paths

    def test_parse_services(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        test_job = pipeline.jobs["test"]
        assert len(test_job.services) == 1
        assert test_job.services[0].name == "postgres:15"

    def test_parse_environment(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        deploy_job = pipeline.jobs["deploy"]
        assert deploy_job.environment is not None
        assert deploy_job.environment.name == "production"
        assert deploy_job.environment.url == "https://app.example.com"

    def test_parse_manual_job(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        deploy_job = pipeline.jobs["deploy"]
        assert deploy_job.when == "manual"

    def test_parse_complex_pipeline(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        assert pipeline is not None
        assert "lint" in pipeline.jobs
        assert "build" in pipeline.jobs
        assert "test" in pipeline.jobs

    def test_parse_extends_resolution(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        # deploy-staging should have inherited from .deploy_template
        deploy = pipeline.jobs.get("deploy-staging")
        assert deploy is not None
        assert "helm" in " ".join(deploy.script)
        assert "kubernetes" in deploy.tags

    def test_parse_parallel_matrix(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        test_job = pipeline.jobs["test"]
        assert test_job.parallel is not None
        assert "matrix" in test_job.parallel

    def test_parse_rules(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        lint_job = pipeline.jobs["lint"]
        assert len(lint_job.rules) == 2

    def test_parse_needs(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        security = pipeline.jobs["security-scan"]
        assert "build" in security.needs

    def test_parse_trigger(self, parser):
        pipeline = parser.parse_from_content(TRIGGER_PIPELINE)
        trigger_job = pipeline.jobs["trigger-downstream"]
        assert trigger_job.trigger is not None
        assert trigger_job.trigger["project"] == "team/downstream-service"

    def test_parse_default_propagation(self, parser):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        assert pipeline.default.get("image") == "python:3.11"

    def test_parse_cache(self, parser):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        test_job = pipeline.jobs["test"]
        assert test_job.cache is not None
        assert test_job.cache.key == "pip-cache"
        assert ".pip/" in test_job.cache.paths

    def test_parse_invalid_yaml(self, parser):
        result = parser.parse_from_content("invalid: [yaml: {{broken")
        assert result is None

    def test_parse_empty_content(self, parser):
        result = parser.parse_from_content("")
        assert result is None


# --- Mapper Tests ---

class TestFeatureMapper:
    def test_map_variables(self, mapper):
        gl_vars = {"APP_NAME": "myapp", "VERSION": {"value": "1.0"}}
        result = mapper.map_variables(gl_vars)
        assert result["APP_NAME"] == "myapp"
        assert result["VERSION"] == "1.0"

    def test_translate_ci_variables(self, mapper):
        result = mapper._translate_variable_refs("$CI_COMMIT_SHA")
        assert "github.sha" in result

    def test_translate_registry_vars(self, mapper):
        result = mapper._translate_variable_refs("$CI_REGISTRY_IMAGE:$CI_COMMIT_SHA")
        assert "ghcr.io" in result
        assert "github.sha" in result

    def test_map_runner_tags_standard(self, mapper):
        assert mapper.map_runner_tags(["linux"]) == "ubuntu-latest"
        assert mapper.map_runner_tags(["windows"]) == "windows-latest"
        assert mapper.map_runner_tags(["macos"]) == "macos-latest"

    def test_map_runner_tags_custom(self, mapper):
        result = mapper.map_runner_tags(["custom-runner"])
        assert result == "custom-runner"
        assert len(mapper.issues) > 0

    def test_map_runner_tags_empty(self, mapper):
        assert mapper.map_runner_tags([]) == "self-hosted"

    def test_map_timeout(self, mapper):
        assert mapper.map_timeout("1h 30m") == 90
        assert mapper.map_timeout("2h") == 120
        assert mapper.map_timeout("45m") == 45
        assert mapper.map_timeout("3600") == 60

    def test_map_rules_to_conditions(self, mapper):
        from migration_toolkit.pipeline_converter.models import GitLabRule
        rules = [
            GitLabRule(condition='$CI_PIPELINE_SOURCE == "merge_request_event"')
        ]
        result = mapper.map_rules_to_conditions(rules)
        assert "if" in result
        assert "pull_request" in result["if"]

    def test_map_only_except(self, mapper):
        result = mapper.map_only_except(["main", "develop"], None)
        assert "branches" in result
        assert "main" in result["branches"]

    def test_map_environment(self, mapper):
        env = GitLabEnvironment(name="production", url="https://app.example.com")
        result = mapper.map_environment(env)
        assert result["name"] == "production"
        assert result["url"] == "https://app.example.com"

    def test_map_retry(self, mapper):
        result = mapper.map_retry(3)
        assert result["max_attempts"] == 3
        assert "retry" in result["action"]

    def test_map_retry_dict(self, mapper):
        result = mapper.map_retry({"max": 2, "when": ["runner_system_failure"]})
        assert result["max_attempts"] == 2

    def test_variable_map_completeness(self):
        """Ensure all common CI variables are mapped."""
        assert "$CI_COMMIT_SHA" in VARIABLE_MAP
        assert "$CI_COMMIT_BRANCH" in VARIABLE_MAP
        assert "$CI_PROJECT_PATH" in VARIABLE_MAP
        assert "$CI_PIPELINE_ID" in VARIABLE_MAP
        assert "$CI_REGISTRY_IMAGE" in VARIABLE_MAP
        assert "$CI_JOB_TOKEN" in VARIABLE_MAP


# --- Generator Tests ---

class TestWorkflowGenerator:
    def test_generate_simple_workflow(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        assert workflow["name"] == "CI - test-repo"
        assert "on" in workflow
        assert "jobs" in workflow
        assert len(workflow["jobs"]) == 3

    def test_generate_triggers(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        on = workflow["on"]
        assert "push" in on
        assert "workflow_dispatch" in on

    def test_generate_job_with_container(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        build_job = workflow["jobs"]["build"]
        assert "container" in build_job
        assert build_job["container"]["image"] == "python:3.11"

    def test_generate_job_with_services(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        test_job = workflow["jobs"]["test"]
        assert "services" in test_job
        assert "postgres" in test_job["services"]

    def test_generate_checkout_step(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        for job_name, job_config in workflow["jobs"].items():
            steps = job_config["steps"]
            assert steps[0]["uses"] == "actions/checkout@v4"

    def test_generate_artifact_upload(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        build_job = workflow["jobs"]["build"]
        artifact_steps = [s for s in build_job["steps"] if "upload-artifact" in s.get("uses", "")]
        assert len(artifact_steps) == 1

    def test_generate_cache_step(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        test_job = workflow["jobs"]["test"]
        cache_steps = [s for s in test_job["steps"] if "cache" in s.get("uses", "")]
        assert len(cache_steps) == 1

    def test_generate_environment(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        deploy_job = workflow["jobs"]["deploy"]
        assert "environment" in deploy_job
        assert deploy_job["environment"]["name"] == "production"

    def test_generate_manual_condition(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        deploy_job = workflow["jobs"]["deploy"]
        assert "if" in deploy_job
        assert "workflow_dispatch" in deploy_job["if"]

    def test_generate_stage_dependencies(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        test_job = workflow["jobs"]["test"]
        assert "needs" in test_job
        assert "build" in test_job["needs"]

    def test_generate_matrix(self, generator, complex_pipeline):
        workflow = generator.generate(complex_pipeline, "test-repo")
        test_job = workflow["jobs"]["test"]
        assert "strategy" in test_job
        assert "matrix" in test_job["strategy"]

    def test_generate_allow_failure(self, generator, complex_pipeline):
        workflow = generator.generate(complex_pipeline, "test-repo")
        security_job = workflow["jobs"]["security-scan"]
        assert security_job.get("continue-on-error") is True

    def test_generate_needs(self, generator, complex_pipeline):
        workflow = generator.generate(complex_pipeline, "test-repo")
        security_job = workflow["jobs"]["security-scan"]
        assert "build" in security_job["needs"]

    def test_generate_resource_group_as_concurrency(self, generator, complex_pipeline):
        workflow = generator.generate(complex_pipeline, "test-repo")
        deploy_prod = workflow["jobs"]["deploy-production"]
        assert "concurrency" in deploy_prod
        assert deploy_prod["concurrency"]["group"] == "production"

    def test_generate_global_env(self, generator, simple_pipeline):
        workflow = generator.generate(simple_pipeline, "test-repo")
        assert "env" in workflow
        assert "DOCKER_IMAGE" in workflow["env"]

    def test_sanitize_job_names(self, generator):
        assert generator._sanitize_name("job:name") == "job-name"
        assert generator._sanitize_name("job name") == "job-name"
        assert generator._sanitize_name("job/name:with.dots") == "job-name-with-dots"

    def test_generate_reusable_workflow(self, generator, complex_pipeline):
        reusable = generator.generate_reusable_workflow(
            complex_pipeline, "test-pattern", ["lint", "build"]
        )
        assert reusable["on"]["workflow_call"] is not None
        assert "jobs" in reusable


# --- Analyzer Tests ---

class TestCompatibilityAnalyzer:
    def test_analyze_simple_pipeline(self, analyzer, simple_pipeline):
        readiness = analyzer.analyze(simple_pipeline, "test-repo")
        assert readiness.repo_name == "test-repo"
        assert readiness.total_jobs == 3
        assert readiness.score in (
            ReadinessScore.FULLY_AUTOMATED,
            ReadinessScore.PARTIALLY_AUTOMATED,
        )

    def test_analyze_complex_pipeline(self, analyzer, complex_pipeline):
        readiness = analyzer.analyze(complex_pipeline, "complex-repo")
        assert readiness.total_jobs > 0
        assert readiness.converted_jobs + readiness.partial_jobs + readiness.failed_jobs == readiness.total_jobs

    def test_detect_dind(self, analyzer, complex_pipeline):
        readiness = analyzer.analyze(complex_pipeline, "dind-repo")
        # Build job uses docker:24-dind service
        issues = analyzer.issues
        dind_issues = [i for i in issues if i.feature == "dind"]
        assert len(dind_issues) > 0

    def test_detect_trigger(self, analyzer):
        pipeline = GitLabPipeline(
            stages=["build", "downstream"],
            jobs={
                "build": GitLabJob(name="build", stage="build", script=["make"]),
                "trigger": GitLabJob(
                    name="trigger",
                    stage="downstream",
                    trigger={"project": "other/repo", "branch": "main"},
                ),
            },
        )
        readiness = analyzer.analyze(pipeline, "trigger-repo")
        multi_proj_issues = [i for i in analyzer.issues if "multi_project" in i.feature]
        assert len(multi_proj_issues) > 0

    def test_readiness_score_fully_automated(self, analyzer):
        pipeline = GitLabPipeline(
            stages=["build"],
            jobs={
                "build": GitLabJob(name="build", stage="build", script=["make"]),
            },
        )
        readiness = analyzer.analyze(pipeline, "simple-repo")
        assert readiness.score == ReadinessScore.FULLY_AUTOMATED

    def test_estimated_effort(self, analyzer, simple_pipeline):
        readiness = analyzer.analyze(simple_pipeline, "test-repo")
        assert readiness.estimated_effort != ""

    def test_feature_report(self, analyzer, complex_pipeline):
        analyzer.analyze(complex_pipeline, "complex-repo")
        features = analyzer.get_feature_report(complex_pipeline)
        assert len(features) > 0
        feature_names = [f["feature"] for f in features]
        assert any("services" in f for f in feature_names)

    def test_challenges(self, analyzer, complex_pipeline):
        analyzer.analyze(complex_pipeline, "complex-repo")
        challenges = analyzer.get_challenges(complex_pipeline)
        assert isinstance(challenges, list)


# --- Validator Tests ---

class TestWorkflowValidator:
    def test_validate_valid_workflow(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {"branches": ["main"]}},
            "jobs": {
                "build": {
                    "runs-on": "ubuntu-latest",
                    "steps": [
                        {"name": "Checkout", "uses": "actions/checkout@v4"},
                        {"name": "Build", "run": "make build"},
                    ],
                }
            },
        }
        result = validator.validate(workflow)
        assert result["valid"] is True
        assert result["summary"]["error_count"] == 0

    def test_validate_missing_on(self, validator):
        workflow = {"name": "CI", "jobs": {"build": {"runs-on": "ubuntu-latest", "steps": [{"run": "echo hi"}]}}}
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_missing_jobs(self, validator):
        workflow = {"name": "CI", "on": {"push": {}}}
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_missing_runs_on(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {}},
            "jobs": {"build": {"steps": [{"run": "echo test"}]}},
        }
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_step_without_run_or_uses(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {}},
            "jobs": {
                "build": {
                    "runs-on": "ubuntu-latest",
                    "steps": [{"name": "Invalid step"}],
                }
            },
        }
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_circular_dependency(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {}},
            "jobs": {
                "a": {"runs-on": "ubuntu-latest", "needs": ["b"], "steps": [{"run": "echo a"}]},
                "b": {"runs-on": "ubuntu-latest", "needs": ["a"], "steps": [{"run": "echo b"}]},
            },
        }
        result = validator.validate(workflow)
        assert result["valid"] is False
        dep_errors = [e for e in result["errors"] if "Circular" in e["message"]]
        assert len(dep_errors) > 0

    def test_validate_missing_dependency(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {}},
            "jobs": {
                "deploy": {
                    "runs-on": "ubuntu-latest",
                    "needs": ["nonexistent"],
                    "steps": [{"run": "deploy.sh"}],
                },
            },
        }
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_invalid_event(self, validator):
        workflow = {
            "name": "CI",
            "on": {"invalid_event": {}},
            "jobs": {"build": {"runs-on": "ubuntu-latest", "steps": [{"run": "echo"}]}},
        }
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_cron(self, validator):
        workflow = {
            "name": "CI",
            "on": {"schedule": [{"cron": "invalid cron"}]},
            "jobs": {"build": {"runs-on": "ubuntu-latest", "steps": [{"run": "echo"}]}},
        }
        result = validator.validate(workflow)
        assert result["valid"] is False

    def test_validate_secret_detection(self, validator):
        workflow = {
            "name": "CI",
            "on": {"push": {}},
            "jobs": {
                "build": {
                    "runs-on": "ubuntu-latest",
                    "steps": [{"run": "echo ${{ secrets.MY_SECRET }}"}],
                }
            },
        }
        result = validator.validate(workflow)
        assert result["summary"]["warning_count"] > 0


# --- Integration Tests ---

class TestEndToEnd:
    def test_full_conversion_simple(self, config, parser, generator, validator):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        workflow = generator.generate(pipeline, "simple-app")
        result = validator.validate(workflow)
        assert result["valid"] is True

    def test_full_conversion_complex(self, config, parser, generator, validator):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        workflow = generator.generate(pipeline, "complex-app")
        result = validator.validate(workflow)
        # Complex pipeline may have warnings but should be structurally valid
        assert result["summary"]["total_jobs"] > 0

    def test_workflow_yaml_output(self, config, parser, generator):
        pipeline = parser.parse_from_content(SIMPLE_PIPELINE)
        workflow = generator.generate(pipeline, "test-app")
        # Ensure it's valid YAML
        yaml_str = yaml.dump(workflow, default_flow_style=False, sort_keys=False)
        reparsed = yaml.safe_load(yaml_str)
        assert reparsed["name"] == "CI - test-app"
        assert "jobs" in reparsed

    def test_conversion_with_analysis(self, config, parser, generator, analyzer, validator):
        pipeline = parser.parse_from_content(COMPLEX_PIPELINE)
        readiness = analyzer.analyze(pipeline, "analyzed-repo")
        workflow = generator.generate(pipeline, "analyzed-repo")
        validation = validator.validate(workflow)

        assert readiness.total_jobs > 0
        assert readiness.score is not None
        assert validation["summary"]["total_jobs"] == readiness.total_jobs
