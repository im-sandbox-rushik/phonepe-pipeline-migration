"""Unit tests for validation engine."""

import pytest
from unittest.mock import MagicMock, patch
from migration_toolkit.validation_engine.validator import (
    ValidationEngine,
    CheckResult,
    RepoValidation,
)


class TestCheckResult:
    def test_pass_result(self):
        result = CheckResult(
            check_name="Branches",
            passed=True,
            expected="5",
            actual="5",
            message="All branches matched",
        )
        assert result.passed is True

    def test_fail_result(self):
        result = CheckResult(
            check_name="Tags",
            passed=False,
            expected="3",
            actual="2",
            message="Missing: v1.0.0",
        )
        assert result.passed is False


class TestRepoValidation:
    def test_all_pass(self):
        val = RepoValidation(repo_name="test-repo")
        val.checks = [
            CheckResult("A", True),
            CheckResult("B", True),
            CheckResult("C", True),
        ]
        assert val.passed is True
        assert val.pass_count == 3
        assert val.fail_count == 0

    def test_partial_fail(self):
        val = RepoValidation(repo_name="test-repo")
        val.checks = [
            CheckResult("A", True),
            CheckResult("B", False),
            CheckResult("C", True),
        ]
        assert val.passed is False
        assert val.pass_count == 2
        assert val.fail_count == 1


class TestValidationEngine:
    @pytest.fixture
    def config(self):
        return {
            "gitlab": {
                "url": "https://gitlab.test.com",
                "private_token": "test-token",
                "groups": ["test-group"],
            },
            "github": {
                "url": "https://github.test.com",
                "token": "test-token",
                "organization": "test-org",
            },
            "validation": {
                "checks": ["commit_sha", "branches", "tags"],
            },
        }

    @patch("migration_toolkit.validation_engine.validator.gitlab.Gitlab")
    @patch("migration_toolkit.validation_engine.validator.Github")
    def test_engine_initialization(self, mock_gh, mock_gl, config):
        engine = ValidationEngine(config)
        assert engine.checks == ["commit_sha", "branches", "tags"]


class TestPipelineConverter:
    """Tests for pipeline converter logic."""

    def test_convert_variables(self):
        from migration_toolkit.pipeline_converter.converter import PipelineConverter

        config = {
            "gitlab": {
                "url": "https://gitlab.test.com",
                "private_token": "test",
                "groups": [],
            },
            "github": {
                "url": "https://github.test.com",
                "token": "test",
                "organization": "test",
            },
        }

        with patch("migration_toolkit.pipeline_converter.converter.gitlab.Gitlab"):
            converter = PipelineConverter(config)

        # Test variable conversion via mapper
        gl_vars = {"KEY1": "value1", "KEY2": {"value": "value2"}}
        result = converter.mapper.map_variables(gl_vars)
        assert result["KEY1"] == "value1"
        assert result["KEY2"] == "value2"

    def test_convert_script_string(self):
        from migration_toolkit.pipeline_converter.parser import GitLabCIParser

        config = {
            "gitlab": {
                "url": "https://gitlab.test.com",
                "private_token": "test",
                "groups": [],
            },
            "github": {
                "url": "https://github.test.com",
                "token": "test",
                "organization": "test",
            },
        }

        with patch("migration_toolkit.pipeline_converter.parser.gitlab.Gitlab"):
            parser = GitLabCIParser(config)

        assert parser._ensure_list("echo hello") == ["echo hello"]
        assert parser._ensure_list(["a", "b"]) == ["a", "b"]
