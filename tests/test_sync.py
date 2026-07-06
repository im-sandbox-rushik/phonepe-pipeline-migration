"""Tests for sync engine."""

import json
import pytest
from unittest.mock import MagicMock, patch, mock_open
from pathlib import Path

from migration_toolkit.sync_engine.sync_service import SyncService


class TestSyncService:
    @pytest.fixture
    def config(self):
        return {
            "gitlab": {
                "url": "https://gitlab.test.com",
                "private_token": "test-token",
                "groups": ["payments"],
            },
            "github": {
                "url": "https://github.test.com",
                "token": "gh-token",
                "organization": "test-org",
            },
            "sync": {
                "interval_hours": 6,
                "batch_size": 10,
                "retry_max": 3,
                "retry_delay_seconds": 1,
                "include_lfs": True,
            },
        }

    @patch("migration_toolkit.sync_engine.sync_service.Github")
    @patch("migration_toolkit.sync_engine.sync_service.gitlab.Gitlab")
    @patch("pathlib.Path.exists", return_value=False)
    @patch("pathlib.Path.mkdir")
    def test_init_loads_empty_state(self, mock_mkdir, mock_exists, mock_gl, mock_gh, config):
        service = SyncService(config)
        assert service.state == {"repos": {}, "last_run": None}

    @patch("migration_toolkit.sync_engine.sync_service.Github")
    @patch("migration_toolkit.sync_engine.sync_service.gitlab.Gitlab")
    @patch("pathlib.Path.exists", return_value=True)
    @patch("pathlib.Path.mkdir")
    @patch("builtins.open", mock_open(read_data='{"repos": {"1": {"name": "test"}}, "last_run": "2024-01-01"}'))
    def test_init_loads_existing_state(self, mock_mkdir, mock_exists, mock_gl, mock_gh, config):
        service = SyncService(config)
        assert "1" in service.state["repos"]

    @patch("migration_toolkit.sync_engine.sync_service.Github")
    @patch("migration_toolkit.sync_engine.sync_service.gitlab.Gitlab")
    @patch("pathlib.Path.exists", return_value=False)
    @patch("pathlib.Path.mkdir")
    def test_needs_sync_new_repo(self, mock_mkdir, mock_exists, mock_gl, mock_gh, config):
        service = SyncService(config)
        mock_project = MagicMock()
        mock_project.id = 123
        assert service._needs_sync(mock_project) is True

    @patch("migration_toolkit.sync_engine.sync_service.Github")
    @patch("migration_toolkit.sync_engine.sync_service.gitlab.Gitlab")
    @patch("pathlib.Path.exists", return_value=False)
    @patch("pathlib.Path.mkdir")
    def test_needs_sync_unchanged_repo(self, mock_mkdir, mock_exists, mock_gl, mock_gh, config):
        service = SyncService(config)
        service.state["repos"]["123"] = {
            "last_activity_at": "2024-06-01T00:00:00Z"
        }
        mock_project = MagicMock()
        mock_project.id = 123
        mock_project.last_activity_at = "2024-05-01T00:00:00Z"
        assert service._needs_sync(mock_project) is False
