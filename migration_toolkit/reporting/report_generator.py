"""Report Generator - HTML/JSON/CSV migration reports."""

import json
import csv
import logging
from pathlib import Path
from datetime import datetime

from jinja2 import Template

from migration_toolkit.validation_engine.validator import ValidationEngine

logger = logging.getLogger(__name__)

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
    <title>Migration Validation Report</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; margin: 40px; background: #f5f5f5; }
        .container { max-width: 1200px; margin: 0 auto; }
        h1 { color: #333; border-bottom: 2px solid #5b21b6; padding-bottom: 10px; }
        .summary { display: flex; gap: 20px; margin: 20px 0; }
        .card { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); flex: 1; text-align: center; }
        .card h2 { margin: 0; font-size: 2em; }
        .card.pass h2 { color: #16a34a; }
        .card.fail h2 { color: #dc2626; }
        .card.total h2 { color: #2563eb; }
        .card p { color: #666; margin: 5px 0 0 0; }
        table { width: 100%; border-collapse: collapse; background: white; border-radius: 8px; overflow: hidden; box-shadow: 0 2px 4px rgba(0,0,0,0.1); margin-top: 20px; }
        th { background: #5b21b6; color: white; padding: 12px 16px; text-align: left; }
        td { padding: 10px 16px; border-bottom: 1px solid #eee; }
        tr:hover { background: #f8f8f8; }
        .pass { color: #16a34a; font-weight: bold; }
        .fail { color: #dc2626; font-weight: bold; }
        .timestamp { color: #666; font-size: 0.9em; margin-top: 20px; }
        .repo-header { background: #f0f0f0; font-weight: bold; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Migration Validation Report</h1>
        <p class="timestamp">Generated: {{ timestamp }}</p>

        <div class="summary">
            <div class="card total"><h2>{{ total_repos }}</h2><p>Total Repos</p></div>
            <div class="card pass"><h2>{{ passed_repos }}</h2><p>Passed</p></div>
            <div class="card fail"><h2>{{ failed_repos }}</h2><p>Failed</p></div>
        </div>

        <table>
            <thead>
                <tr>
                    <th>Repository</th>
                    <th>Check</th>
                    <th>Status</th>
                    <th>Expected</th>
                    <th>Actual</th>
                    <th>Message</th>
                </tr>
            </thead>
            <tbody>
                {% for repo in results %}
                {% for check in repo.checks %}
                <tr{% if loop.first %} class="repo-header"{% endif %}>
                    <td>{% if loop.first %}{{ repo.repo_name }}{% endif %}</td>
                    <td>{{ check.check_name }}</td>
                    <td class="{{ 'pass' if check.passed else 'fail' }}">{{ '✓ PASS' if check.passed else '✗ FAIL' }}</td>
                    <td>{{ check.expected }}</td>
                    <td>{{ check.actual }}</td>
                    <td>{{ check.message }}</td>
                </tr>
                {% endfor %}
                {% endfor %}
            </tbody>
        </table>
    </div>
</body>
</html>"""


class ReportGenerator:
    """Generates migration validation reports in multiple formats."""

    def __init__(self, config: dict):
        self.config = config
        self.output_dir = Path(
            config.get("reporting", {}).get("output_dir", "./reports")
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _run_validation(self) -> list:
        """Run validation and return results."""
        engine = ValidationEngine(self.config)
        return engine.validate_all()

    def generate(self, fmt: str = "html", output_path: str = None) -> str:
        """Generate report in specified format."""
        results = self._run_validation()

        if fmt == "html":
            return self._generate_html(results, output_path)
        elif fmt == "json":
            return self._generate_json(results, output_path)
        elif fmt == "csv":
            return self._generate_csv(results, output_path)
        else:
            raise ValueError(f"Unsupported format: {fmt}")

    def _generate_html(self, results: list, output_path: str = None) -> str:
        """Generate HTML report."""
        timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        total_repos = len(results)
        passed_repos = sum(1 for r in results if r.passed)
        failed_repos = total_repos - passed_repos

        template = Template(HTML_TEMPLATE)
        html = template.render(
            timestamp=timestamp,
            total_repos=total_repos,
            passed_repos=passed_repos,
            failed_repos=failed_repos,
            results=results,
        )

        path = output_path or str(
            self.output_dir / f"report_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.html"
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)

        logger.info(f"HTML report generated: {path}")
        return path

    def _generate_json(self, results: list, output_path: str = None) -> str:
        """Generate JSON report."""
        data = {
            "timestamp": datetime.utcnow().isoformat(),
            "summary": {
                "total": len(results),
                "passed": sum(1 for r in results if r.passed),
                "failed": sum(1 for r in results if not r.passed),
            },
            "repositories": [],
        }

        for repo_val in results:
            repo_data = {
                "name": repo_val.repo_name,
                "status": "PASS" if repo_val.passed else "FAIL",
                "checks": [],
            }
            for check in repo_val.checks:
                repo_data["checks"].append({
                    "name": check.check_name,
                    "passed": check.passed,
                    "expected": check.expected,
                    "actual": check.actual,
                    "message": check.message,
                })
            data["repositories"].append(repo_data)

        path = output_path or str(
            self.output_dir / f"report_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

        logger.info(f"JSON report generated: {path}")
        return path

    def _generate_csv(self, results: list, output_path: str = None) -> str:
        """Generate CSV report."""
        path = output_path or str(
            self.output_dir / f"report_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
        )

        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Repository", "Check", "Status", "Expected", "Actual", "Message"
            ])
            for repo_val in results:
                for check in repo_val.checks:
                    writer.writerow([
                        repo_val.repo_name,
                        check.check_name,
                        "PASS" if check.passed else "FAIL",
                        check.expected,
                        check.actual,
                        check.message,
                    ])

        logger.info(f"CSV report generated: {path}")
        return path
