"""GitLab CI/CD Pipeline Parser.

Handles parsing of .gitlab-ci.yml files including:
- Include resolution (local, remote, template, project)
- Template/extends inheritance
- Default keyword propagation
- Workflow rules extraction
- Child/parent pipeline detection
"""

import logging
from copy import deepcopy
from typing import Any, Optional

import yaml
import gitlab

from .models import (
    GitLabArtifact,
    GitLabCache,
    GitLabEnvironment,
    GitLabJob,
    GitLabPipeline,
    GitLabRule,
    GitLabService,
    GitLabVariable,
)

logger = logging.getLogger(__name__)

# Keys that are not job definitions
RESERVED_KEYS = frozenset({
    "stages", "variables", "image", "services", "cache",
    "before_script", "after_script", "include", "default",
    "workflow", "pages", ".pre", ".post",
})


class GitLabCIParser:
    """Parses and resolves GitLab CI/CD pipeline configurations."""

    def __init__(self, config: dict):
        self.config = config
        self.gl = gitlab.Gitlab(
            config["gitlab"]["url"],
            private_token=config["gitlab"]["private_token"],
        )
        self._include_cache: dict = {}
        self._templates: dict = {}

    def parse(self, repo_name: str) -> Optional[GitLabPipeline]:
        """Parse a repository's .gitlab-ci.yml into a structured pipeline."""
        raw_config = self._fetch_gitlab_ci(repo_name)
        if not raw_config:
            return None

        # Resolve includes
        resolved = self._resolve_includes(raw_config, repo_name)

        # Build pipeline model
        pipeline = self._build_pipeline(resolved)
        return pipeline

    def parse_from_content(self, content: str) -> Optional[GitLabPipeline]:
        """Parse pipeline from raw YAML content."""
        try:
            raw_config = yaml.safe_load(content)
            if not raw_config or not isinstance(raw_config, dict):
                return None
            pipeline = self._build_pipeline(raw_config)
            return pipeline
        except yaml.YAMLError as e:
            logger.error(f"Failed to parse YAML: {e}")
            return None

    def _fetch_gitlab_ci(self, repo_name: str) -> Optional[dict]:
        """Fetch .gitlab-ci.yml from GitLab repository."""
        groups = self.config["gitlab"].get("groups", [])
        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(search=repo_name, all=True)
                for p in projects:
                    if p.path == repo_name:
                        project = self.gl.projects.get(p.id)
                        f = project.files.get(
                            file_path=".gitlab-ci.yml",
                            ref=project.default_branch,
                        )
                        content = f.decode().decode("utf-8")
                        return yaml.safe_load(content)
            except Exception as e:
                logger.debug(f"Not found in {group_name}: {e}")
                continue
        return None

    def _resolve_includes(self, config: dict, repo_name: str) -> dict:
        """Resolve all include directives and merge configurations."""
        includes = config.get("include", [])
        if not includes:
            return config

        if isinstance(includes, str):
            includes = [includes]
        elif isinstance(includes, dict):
            includes = [includes]

        merged = {}
        for inc in includes:
            included_config = self._fetch_include(inc, repo_name)
            if included_config:
                merged = self._deep_merge(merged, included_config)

        # Original config takes precedence over includes
        merged = self._deep_merge(merged, config)
        merged.pop("include", None)
        return merged

    def _fetch_include(self, include: Any, repo_name: str) -> Optional[dict]:
        """Fetch a single include source."""
        if isinstance(include, str):
            # Local file include
            return self._fetch_local_include(include, repo_name)

        if isinstance(include, dict):
            if "local" in include:
                return self._fetch_local_include(include["local"], repo_name)
            elif "project" in include:
                return self._fetch_project_include(
                    include["project"],
                    include.get("file", []),
                    include.get("ref", "main"),
                )
            elif "remote" in include:
                return self._fetch_remote_include(include["remote"])
            elif "template" in include:
                return self._fetch_template_include(include["template"])

        return None

    def _fetch_local_include(self, path: str, repo_name: str) -> Optional[dict]:
        """Fetch a local include file from the same repo."""
        cache_key = f"{repo_name}:{path}"
        if cache_key in self._include_cache:
            return self._include_cache[cache_key]

        groups = self.config["gitlab"].get("groups", [])
        for group_name in groups:
            try:
                group = self.gl.groups.get(group_name)
                projects = group.projects.list(search=repo_name, all=True)
                for p in projects:
                    if p.path == repo_name:
                        project = self.gl.projects.get(p.id)
                        f = project.files.get(
                            file_path=path.lstrip("/"),
                            ref=project.default_branch,
                        )
                        content = f.decode().decode("utf-8")
                        result = yaml.safe_load(content)
                        self._include_cache[cache_key] = result
                        return result
            except Exception as e:
                logger.debug(f"Local include {path} not found: {e}")
        return None

    def _fetch_project_include(
        self, project_path: str, files: Any, ref: str
    ) -> Optional[dict]:
        """Fetch include from another GitLab project."""
        if isinstance(files, str):
            files = [files]

        merged = {}
        for file_path in files:
            cache_key = f"{project_path}:{file_path}:{ref}"
            if cache_key in self._include_cache:
                merged = self._deep_merge(merged, self._include_cache[cache_key])
                continue
            try:
                project = self.gl.projects.get(project_path)
                f = project.files.get(file_path=file_path.lstrip("/"), ref=ref)
                content = f.decode().decode("utf-8")
                result = yaml.safe_load(content)
                self._include_cache[cache_key] = result
                merged = self._deep_merge(merged, result)
            except Exception as e:
                logger.warning(f"Project include {project_path}:{file_path} failed: {e}")
        return merged if merged else None

    def _fetch_remote_include(self, url: str) -> Optional[dict]:
        """Fetch include from remote URL (logged but not fetched for security)."""
        logger.warning(f"Remote include skipped (security): {url}")
        return None

    def _fetch_template_include(self, template: str) -> Optional[dict]:
        """Return stub for GitLab CI template includes."""
        logger.info(f"Template include noted: {template}")
        return None

    def _build_pipeline(self, config: dict) -> GitLabPipeline:
        """Build a structured GitLabPipeline from raw config dict."""
        pipeline = GitLabPipeline()

        pipeline.stages = config.get("stages", ["build", "test", "deploy"])
        pipeline.variables = config.get("variables", {})
        pipeline.default = config.get("default", {})
        pipeline.workflow = config.get("workflow", {})
        pipeline.include = config.get("include", [])
        pipeline.image = config.get("image", "")
        pipeline.before_script = config.get("before_script", [])
        pipeline.after_script = config.get("after_script", [])

        # Parse services
        raw_services = config.get("services", [])
        pipeline.services = [self._parse_service(s) for s in raw_services]

        # Parse cache
        if "cache" in config:
            pipeline.cache = self._parse_cache(config["cache"])

        # Extract and parse jobs
        templates = {}
        jobs = {}
        for key, value in config.items():
            if key in RESERVED_KEYS:
                continue
            if not isinstance(value, dict):
                continue
            # Hidden jobs (templates) start with dot
            if key.startswith("."):
                templates[key] = value
            elif "script" in value or "trigger" in value or "extends" in value:
                jobs[key] = value

        self._templates = templates

        # Resolve extends/inheritance
        for job_name, job_config in jobs.items():
            resolved = self._resolve_extends(job_config, templates)
            # Apply defaults
            resolved = self._apply_defaults(resolved, pipeline.default)
            pipeline.jobs[job_name] = self._parse_job(job_name, resolved)

        return pipeline

    def _resolve_extends(self, job_config: dict, templates: dict) -> dict:
        """Resolve extends keyword by merging template configurations."""
        extends = job_config.get("extends")
        if not extends:
            return job_config

        if isinstance(extends, str):
            extends = [extends]

        merged = {}
        for template_name in extends:
            template = templates.get(template_name, {})
            if template:
                # Recursively resolve extends in templates
                resolved_template = self._resolve_extends(template, templates)
                merged = self._deep_merge(merged, resolved_template)

        # Job config overrides template
        merged = self._deep_merge(merged, job_config)
        merged.pop("extends", None)
        return merged

    def _apply_defaults(self, job_config: dict, defaults: dict) -> dict:
        """Apply default configuration to a job."""
        if not defaults:
            return job_config

        inherit = job_config.get("inherit", {})
        inherit_default = inherit.get("default", True)

        if inherit_default is False:
            return job_config

        if isinstance(inherit_default, list):
            # Only inherit specified keys
            filtered_defaults = {
                k: v for k, v in defaults.items() if k in inherit_default
            }
        else:
            filtered_defaults = defaults

        # Defaults are applied only for keys not present in job
        result = deepcopy(filtered_defaults)
        result = self._deep_merge(result, job_config)
        return result

    def _parse_job(self, name: str, config: dict) -> GitLabJob:
        """Parse a raw job config dict into a GitLabJob model."""
        job = GitLabJob(name=name)
        job.stage = config.get("stage", "test")
        job.script = self._ensure_list(config.get("script", []))
        job.before_script = self._ensure_list(config.get("before_script", []))
        job.after_script = self._ensure_list(config.get("after_script", []))
        job.when = config.get("when", "on_success")
        job.allow_failure = config.get("allow_failure", False)
        job.timeout = config.get("timeout", "")
        job.retry = config.get("retry")
        job.parallel = config.get("parallel")
        job.trigger = config.get("trigger")
        job.resource_group = config.get("resource_group", "")
        job.interruptible = config.get("interruptible", False)
        job.extends = config.get("extends")
        job.inherit = config.get("inherit", {})
        job.release = config.get("release", {})
        job.tags = config.get("tags", [])

        # Image
        image = config.get("image", "")
        if isinstance(image, dict):
            job.image = image.get("name", "")
            job.image_entrypoint = image.get("entrypoint", [])
        else:
            job.image = image

        # Services
        raw_services = config.get("services", [])
        job.services = [self._parse_service(s) for s in raw_services]

        # Variables
        job.variables = config.get("variables", {})

        # Rules
        raw_rules = config.get("rules", [])
        job.rules = [self._parse_rule(r) for r in raw_rules]

        # Only/Except (legacy)
        job.only = config.get("only")
        job.except_ = config.get("except")

        # Needs/dependencies
        job.needs = config.get("needs", [])
        job.dependencies = config.get("dependencies", [])

        # Artifacts
        if "artifacts" in config:
            job.artifacts = self._parse_artifacts(config["artifacts"])

        # Cache
        if "cache" in config:
            job.cache = self._parse_cache(config["cache"])

        # Environment
        if "environment" in config:
            job.environment = self._parse_environment(config["environment"])

        return job

    def _parse_service(self, service: Any) -> GitLabService:
        """Parse a service definition."""
        if isinstance(service, str):
            return GitLabService(name=service)
        if isinstance(service, dict):
            return GitLabService(
                name=service.get("name", ""),
                alias=service.get("alias", ""),
                entrypoint=service.get("entrypoint", []),
                command=service.get("command", []),
                variables=service.get("variables", {}),
            )
        return GitLabService()

    def _parse_rule(self, rule: Any) -> GitLabRule:
        """Parse a rule definition."""
        if isinstance(rule, dict):
            return GitLabRule(
                condition=rule.get("if", ""),
                changes=rule.get("changes", []),
                exists=rule.get("exists", []),
                when=rule.get("when", "on_success"),
                allow_failure=rule.get("allow_failure", False),
                variables=rule.get("variables", {}),
            )
        return GitLabRule()

    def _parse_artifacts(self, artifacts: Any) -> GitLabArtifact:
        """Parse artifacts configuration."""
        if isinstance(artifacts, dict):
            return GitLabArtifact(
                paths=artifacts.get("paths", []),
                reports=artifacts.get("reports", {}),
                expire_in=artifacts.get("expire_in", ""),
                when=artifacts.get("when", "on_success"),
                name=artifacts.get("name", ""),
                untracked=artifacts.get("untracked", False),
                exclude=artifacts.get("exclude", []),
            )
        return GitLabArtifact()

    def _parse_cache(self, cache: Any) -> GitLabCache:
        """Parse cache configuration."""
        if isinstance(cache, dict):
            key = cache.get("key", "")
            if isinstance(key, dict):
                key = "-".join(key.get("files", []))
            return GitLabCache(
                key=str(key),
                paths=cache.get("paths", []),
                policy=cache.get("policy", "pull-push"),
                untracked=cache.get("untracked", False),
                when=cache.get("when", "on_success"),
            )
        return GitLabCache()

    def _parse_environment(self, env: Any) -> GitLabEnvironment:
        """Parse environment configuration."""
        if isinstance(env, str):
            return GitLabEnvironment(name=env)
        if isinstance(env, dict):
            return GitLabEnvironment(
                name=env.get("name", ""),
                url=env.get("url", ""),
                on_stop=env.get("on_stop", ""),
                action=env.get("action", "start"),
                auto_stop_in=env.get("auto_stop_in", ""),
                kubernetes=env.get("kubernetes", {}),
            )
        return GitLabEnvironment()

    def _ensure_list(self, value: Any) -> list:
        """Ensure value is a list."""
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return [value]
        return []

    def _deep_merge(self, base: dict, override: dict) -> dict:
        """Deep merge two dicts. Override takes precedence."""
        result = deepcopy(base)
        for key, value in override.items():
            if (
                key in result
                and isinstance(result[key], dict)
                and isinstance(value, dict)
            ):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = deepcopy(value)
        return result
