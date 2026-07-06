"""Migration Scheduler - Runs sync and validation on a schedule."""

import logging
import time
import signal
import sys
from datetime import datetime

import schedule

from migration_toolkit.sync_engine.sync_service import SyncService
from migration_toolkit.validation_engine.validator import ValidationEngine
from migration_toolkit.reporting.report_generator import ReportGenerator

logger = logging.getLogger(__name__)


class MigrationScheduler:
    """Scheduler for periodic migration sync and validation."""

    def __init__(self, config: dict):
        self.config = config
        self.running = True
        signal.signal(signal.SIGINT, self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

    def _shutdown(self, signum, frame):
        """Graceful shutdown handler."""
        logger.info("Shutdown signal received, stopping scheduler...")
        self.running = False
        sys.exit(0)

    def _run_job(self):
        """Execute a full sync + validation + report cycle."""
        start = datetime.utcnow()
        logger.info(f"=== Scheduled run started at {start.isoformat()} ===")

        try:
            # Sync
            sync_service = SyncService(self.config)
            sync_results = sync_service.run_sync()
            logger.info(
                f"Sync: {sync_results['synced']}/{sync_results['total']} repos"
            )

            # Validate
            validator = ValidationEngine(self.config)
            val_results = validator.validate_all()
            passed = sum(1 for r in val_results if r.passed)
            logger.info(f"Validation: {passed}/{len(val_results)} repos passed")

            # Report
            reporter = ReportGenerator(self.config)
            report_path = reporter.generate(
                self.config.get("reporting", {}).get("format", "json")
            )
            logger.info(f"Report: {report_path}")

        except Exception as e:
            logger.error(f"Scheduled run failed: {e}", exc_info=True)

        elapsed = (datetime.utcnow() - start).total_seconds()
        logger.info(f"=== Scheduled run completed in {elapsed:.1f}s ===")

    def _parse_interval(self, interval: str) -> int:
        """Parse interval string to hours."""
        interval = interval.strip().lower()
        if interval.endswith("h"):
            return int(interval[:-1])
        elif interval.endswith("m"):
            return int(interval[:-1]) / 60
        elif interval.endswith("d"):
            return int(interval[:-1]) * 24
        return int(interval)

    def start(self, interval: str = "6h"):
        """Start the scheduler with given interval."""
        hours = self._parse_interval(interval)
        logger.info(f"Starting scheduler with {hours}h interval")

        # Schedule the job
        schedule.every(hours).hours.do(self._run_job)

        # Run immediately on start
        self._run_job()

        # Keep running
        while self.running:
            schedule.run_pending()
            time.sleep(60)

    def run_once(self):
        """Execute a single sync + validation run."""
        self._run_job()
