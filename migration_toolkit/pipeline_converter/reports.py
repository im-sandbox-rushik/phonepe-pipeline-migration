"""Conversion Reports Generator.

Generates comprehensive reports for the pipeline conversion process:
- Conversion report
- Compatibility report
- Unsupported feature report
- Manual intervention report
- Validation report
- Repository readiness report
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import (
    ConversionResult,
    FeatureSupport,
    ReadinessScore,
    RepositoryReadiness,
)
from .mapper import FEATURE_MATRIX

logger = logging.getLogger(__name__)


class ConversionReportGenerator:
    """Generates pipeline conversion reports."""

    def __init__(self, output_dir: str = "./reports/pipeline_conversion"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate_all_reports(
        self,
        results: list[ConversionResult],
        readiness_list: list[RepositoryReadiness],
    ) -> dict:
        """Generate all report types."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        reports = {}

        reports["conversion"] = self._generate_conversion_report(results, timestamp)
        reports["compatibility"] = self._generate_compatibility_report(results, timestamp)
        reports["unsupported"] = self._generate_unsupported_report(results, timestamp)
        reports["manual_intervention"] = self._generate_manual_report(results, timestamp)
        reports["validation"] = self._generate_validation_report(results, timestamp)
        reports["readiness"] = self._generate_readiness_report(readiness_list, timestamp)
        reports["summary"] = self._generate_summary_report(results, readiness_list, timestamp)

        return reports

    def _generate_conversion_report(
        self, results: list[ConversionResult], timestamp: str
    ) -> str:
        """Generate conversion report showing what was converted."""
        report = {
            "report_type": "Pipeline Conversion Report",
            "generated_at": timestamp,
            "total_repositories": len(results),
            "successful": sum(1 for r in results if r.success),
            "failed": sum(1 for r in results if not r.success),
            "repositories": [],
        }

        for result in results:
            repo_entry = {
                "name": result.repo_name,
                "status": "success" if result.success else "failed",
                "readiness": result.readiness_score.value,
                "output_files": result.output_files,
                "jobs_converted": len(result.workflow.get("jobs", {})) if result.workflow else 0,
                "issues_count": len(result.issues),
                "error": result.error if not result.success else None,
            }
            report["repositories"].append(repo_entry)

        filepath = self.output_dir / f"conversion_report_{timestamp}.json"
        self._write_json(filepath, report)

        # Also generate HTML
        html_path = self.output_dir / f"conversion_report_{timestamp}.html"
        self._write_conversion_html(html_path, report)

        return str(filepath)

    def _generate_compatibility_report(
        self, results: list[ConversionResult], timestamp: str
    ) -> str:
        """Generate feature compatibility report."""
        report = {
            "report_type": "Feature Compatibility Report",
            "generated_at": timestamp,
            "feature_matrix": [],
            "per_repository": [],
        }

        # Global feature matrix
        for key, mapping in FEATURE_MATRIX.items():
            report["feature_matrix"].append({
                "gitlab_feature": mapping.gitlab_feature,
                "github_equivalent": mapping.github_equivalent,
                "support_level": mapping.support.value,
                "notes": mapping.notes,
            })

        # Per-repo features used
        for result in results:
            repo_features = {
                "name": result.repo_name,
                "features_used": [
                    {
                        "feature": fm.gitlab_feature,
                        "support": fm.support.value,
                    }
                    for fm in result.feature_mappings
                ],
            }
            report["per_repository"].append(repo_features)

        filepath = self.output_dir / f"compatibility_report_{timestamp}.json"
        self._write_json(filepath, report)
        return str(filepath)

    def _generate_unsupported_report(
        self, results: list[ConversionResult], timestamp: str
    ) -> str:
        """Generate report of unsupported features."""
        report = {
            "report_type": "Unsupported Features Report",
            "generated_at": timestamp,
            "total_unsupported": 0,
            "features": [],
            "per_repository": [],
        }

        all_unsupported = set()
        for result in results:
            repo_unsupported = []
            for feature in result.unsupported_features:
                all_unsupported.add(feature)
                repo_unsupported.append(feature)

            if repo_unsupported:
                report["per_repository"].append({
                    "name": result.repo_name,
                    "unsupported_features": repo_unsupported,
                })

        report["total_unsupported"] = len(all_unsupported)
        for feature in all_unsupported:
            mapping = FEATURE_MATRIX.get(feature)
            if mapping:
                report["features"].append({
                    "feature": mapping.gitlab_feature,
                    "reason": mapping.notes,
                    "workaround": mapping.conversion_method or "Manual conversion required",
                })

        filepath = self.output_dir / f"unsupported_report_{timestamp}.json"
        self._write_json(filepath, report)
        return str(filepath)

    def _generate_manual_report(
        self, results: list[ConversionResult], timestamp: str
    ) -> str:
        """Generate manual intervention report."""
        report = {
            "report_type": "Manual Intervention Report",
            "generated_at": timestamp,
            "total_interventions": 0,
            "repositories": [],
        }

        for result in results:
            if result.manual_interventions:
                repo_entry = {
                    "name": result.repo_name,
                    "interventions": [],
                }
                for intervention in result.manual_interventions:
                    repo_entry["interventions"].append({
                        "feature": intervention.feature,
                        "description": intervention.message,
                        "action_required": intervention.suggestion,
                        "severity": intervention.severity,
                        "job": intervention.job_name,
                    })
                report["repositories"].append(repo_entry)
                report["total_interventions"] += len(result.manual_interventions)

        filepath = self.output_dir / f"manual_intervention_report_{timestamp}.json"
        self._write_json(filepath, report)
        return str(filepath)

    def _generate_validation_report(
        self, results: list[ConversionResult], timestamp: str
    ) -> str:
        """Generate validation results report."""
        report = {
            "report_type": "Validation Report",
            "generated_at": timestamp,
            "total_validated": len(results),
            "passed": 0,
            "failed": 0,
            "repositories": [],
        }

        for result in results:
            validation = result.validation_result
            is_valid = validation.get("valid", False)
            if is_valid:
                report["passed"] += 1
            else:
                report["failed"] += 1

            report["repositories"].append({
                "name": result.repo_name,
                "valid": is_valid,
                "errors": validation.get("errors", []),
                "warnings": validation.get("warnings", []),
                "actionlint": validation.get("actionlint"),
            })

        filepath = self.output_dir / f"validation_report_{timestamp}.json"
        self._write_json(filepath, report)
        return str(filepath)

    def _generate_readiness_report(
        self, readiness_list: list[RepositoryReadiness], timestamp: str
    ) -> str:
        """Generate repository readiness report."""
        report = {
            "report_type": "Repository Readiness Report",
            "generated_at": timestamp,
            "summary": {
                "total": len(readiness_list),
                "fully_automated": sum(
                    1 for r in readiness_list
                    if r.score == ReadinessScore.FULLY_AUTOMATED
                ),
                "partially_automated": sum(
                    1 for r in readiness_list
                    if r.score == ReadinessScore.PARTIALLY_AUTOMATED
                ),
                "manual_required": sum(
                    1 for r in readiness_list
                    if r.score == ReadinessScore.MANUAL_INTERVENTION
                ),
            },
            "repositories": [],
        }

        for readiness in readiness_list:
            report["repositories"].append({
                "name": readiness.repo_name,
                "score": readiness.score.value,
                "total_jobs": readiness.total_jobs,
                "converted_jobs": readiness.converted_jobs,
                "partial_jobs": readiness.partial_jobs,
                "failed_jobs": readiness.failed_jobs,
                "estimated_effort": readiness.estimated_effort,
                "blockers": readiness.blockers,
                "manual_steps": readiness.manual_steps,
            })

        filepath = self.output_dir / f"readiness_report_{timestamp}.json"
        self._write_json(filepath, report)

        # Also generate HTML
        html_path = self.output_dir / f"readiness_report_{timestamp}.html"
        self._write_readiness_html(html_path, report)

        return str(filepath)

    def _generate_summary_report(
        self,
        results: list[ConversionResult],
        readiness_list: list[RepositoryReadiness],
        timestamp: str,
    ) -> str:
        """Generate executive summary report."""
        total = len(results)
        successful = sum(1 for r in results if r.success)
        fully_auto = sum(
            1 for r in readiness_list if r.score == ReadinessScore.FULLY_AUTOMATED
        )

        report = {
            "report_type": "Pipeline Migration Summary",
            "generated_at": timestamp,
            "overview": {
                "total_repositories": total,
                "conversion_success_rate": f"{(successful / total * 100):.1f}%" if total else "0%",
                "fully_automated_rate": f"{(fully_auto / total * 100):.1f}%" if total else "0%",
            },
            "readiness_breakdown": {
                "fully_automated": fully_auto,
                "partially_automated": sum(
                    1 for r in readiness_list
                    if r.score == ReadinessScore.PARTIALLY_AUTOMATED
                ),
                "manual_required": sum(
                    1 for r in readiness_list
                    if r.score == ReadinessScore.MANUAL_INTERVENTION
                ),
            },
            "top_issues": self._get_top_issues(results),
            "recommendations": self._get_recommendations(results, readiness_list),
        }

        filepath = self.output_dir / f"migration_summary_{timestamp}.json"
        self._write_json(filepath, report)
        return str(filepath)

    def _get_top_issues(self, results: list[ConversionResult]) -> list[dict]:
        """Get most common issues across all conversions."""
        issue_counts: dict[str, int] = {}
        for result in results:
            for issue in result.issues:
                key = f"{issue.feature}: {issue.message}"
                issue_counts[key] = issue_counts.get(key, 0) + 1

        sorted_issues = sorted(issue_counts.items(), key=lambda x: x[1], reverse=True)
        return [
            {"issue": k, "occurrences": v}
            for k, v in sorted_issues[:10]
        ]

    def _get_recommendations(
        self,
        results: list[ConversionResult],
        readiness_list: list[RepositoryReadiness],
    ) -> list[str]:
        """Generate actionable recommendations."""
        recommendations = []

        # Check for common patterns
        has_dind = any(
            "dind" in i.feature
            for r in results for i in r.issues
        )
        has_multi_project = any(
            "multi_project" in i.feature
            for r in results for i in r.issues
        )

        if has_dind:
            recommendations.append(
                "Configure self-hosted runners with Docker support for DinD workloads"
            )
        if has_multi_project:
            recommendations.append(
                "Design cross-repository workflow trigger strategy using repository_dispatch"
            )

        manual_count = sum(
            1 for r in readiness_list if r.score == ReadinessScore.MANUAL_INTERVENTION
        )
        if manual_count > 0:
            recommendations.append(
                f"{manual_count} repositories need manual intervention - prioritize review"
            )

        recommendations.append(
            "Run validation in a staging environment before production cutover"
        )
        recommendations.append(
            "Set up self-hosted runner labels matching GitLab runner tags"
        )

        return recommendations

    def _write_json(self, filepath: Path, data: dict):
        """Write JSON report to file."""
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2, default=str)
        logger.info(f"Report written: {filepath}")

    def _write_conversion_html(self, filepath: Path, report: dict):
        """Write HTML conversion report."""
        html = self._get_html_template("Pipeline Conversion Report", report)
        repos_html = ""
        for repo in report["repositories"]:
            status_color = "#28a745" if repo["status"] == "success" else "#dc3545"
            repos_html += f"""
            <tr>
                <td>{repo['name']}</td>
                <td style="color: {status_color}; font-weight: bold;">{repo['status'].upper()}</td>
                <td>{repo['readiness']}</td>
                <td>{repo['jobs_converted']}</td>
                <td>{repo['issues_count']}</td>
            </tr>"""

        body = f"""
        <div class="summary-cards">
            <div class="card success">
                <h3>{report['successful']}</h3>
                <p>Successful</p>
            </div>
            <div class="card error">
                <h3>{report['failed']}</h3>
                <p>Failed</p>
            </div>
            <div class="card info">
                <h3>{report['total_repositories']}</h3>
                <p>Total</p>
            </div>
        </div>
        <table>
            <thead>
                <tr>
                    <th>Repository</th>
                    <th>Status</th>
                    <th>Readiness</th>
                    <th>Jobs Converted</th>
                    <th>Issues</th>
                </tr>
            </thead>
            <tbody>{repos_html}</tbody>
        </table>"""

        html = html.replace("{{BODY}}", body)
        with open(filepath, "w") as f:
            f.write(html)

    def _write_readiness_html(self, filepath: Path, report: dict):
        """Write HTML readiness report."""
        html = self._get_html_template("Repository Readiness Report", report)
        summary = report["summary"]

        repos_html = ""
        for repo in report["repositories"]:
            score = repo["score"]
            if score == "Fully Automated":
                badge = '<span class="badge badge-success">Fully Automated</span>'
            elif score == "Partially Automated":
                badge = '<span class="badge badge-warning">Partially Automated</span>'
            else:
                badge = '<span class="badge badge-error">Manual Required</span>'

            blockers_html = ""
            if repo["blockers"]:
                blockers_html = "<ul>" + "".join(
                    f"<li>{b}</li>" for b in repo["blockers"]
                ) + "</ul>"

            repos_html += f"""
            <tr>
                <td>{repo['name']}</td>
                <td>{badge}</td>
                <td>{repo['converted_jobs']}/{repo['total_jobs']}</td>
                <td>{repo['estimated_effort']}</td>
                <td>{blockers_html or 'None'}</td>
            </tr>"""

        body = f"""
        <div class="summary-cards">
            <div class="card success">
                <h3>{summary['fully_automated']}</h3>
                <p>Fully Automated</p>
            </div>
            <div class="card warning">
                <h3>{summary['partially_automated']}</h3>
                <p>Partially Automated</p>
            </div>
            <div class="card error">
                <h3>{summary['manual_required']}</h3>
                <p>Manual Required</p>
            </div>
        </div>
        <table>
            <thead>
                <tr>
                    <th>Repository</th>
                    <th>Readiness Score</th>
                    <th>Jobs (Converted/Total)</th>
                    <th>Estimated Effort</th>
                    <th>Blockers</th>
                </tr>
            </thead>
            <tbody>{repos_html}</tbody>
        </table>"""

        html = html.replace("{{BODY}}", body)
        with open(filepath, "w") as f:
            f.write(html)

    def _get_html_template(self, title: str, report: dict) -> str:
        """Get base HTML template."""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
               background: #f5f5f5; padding: 2rem; color: #333; }}
        .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                   color: white; padding: 2rem; border-radius: 12px; margin-bottom: 2rem; }}
        .header h1 {{ font-size: 1.8rem; margin-bottom: 0.5rem; }}
        .header p {{ opacity: 0.9; }}
        .summary-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                          gap: 1rem; margin-bottom: 2rem; }}
        .card {{ background: white; border-radius: 8px; padding: 1.5rem; text-align: center;
                 box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .card h3 {{ font-size: 2rem; margin-bottom: 0.5rem; }}
        .card.success h3 {{ color: #28a745; }}
        .card.warning h3 {{ color: #ffc107; }}
        .card.error h3 {{ color: #dc3545; }}
        .card.info h3 {{ color: #17a2b8; }}
        table {{ width: 100%; border-collapse: collapse; background: white;
                 border-radius: 8px; overflow: hidden; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        th {{ background: #f8f9fa; padding: 1rem; text-align: left; font-weight: 600;
              border-bottom: 2px solid #dee2e6; }}
        td {{ padding: 0.75rem 1rem; border-bottom: 1px solid #dee2e6; }}
        tr:hover {{ background: #f8f9fa; }}
        .badge {{ padding: 0.25rem 0.75rem; border-radius: 12px; font-size: 0.85rem; font-weight: 500; }}
        .badge-success {{ background: #d4edda; color: #155724; }}
        .badge-warning {{ background: #fff3cd; color: #856404; }}
        .badge-error {{ background: #f8d7da; color: #721c24; }}
    </style>
</head>
<body>
    <div class="header">
        <h1>{title}</h1>
        <p>Generated: {report['generated_at']}</p>
    </div>
    {{{{BODY}}}}
</body>
</html>"""
