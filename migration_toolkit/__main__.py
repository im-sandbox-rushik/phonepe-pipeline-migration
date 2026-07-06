"""CLI entry point for migration toolkit."""

import click
import yaml
import os
import logging
from pathlib import Path

from migration_toolkit.sync_engine.sync_service import SyncService
from migration_toolkit.validation_engine.validator import ValidationEngine
from migration_toolkit.pipeline_converter.converter import PipelineConverter
from migration_toolkit.reporting.report_generator import ReportGenerator
from migration_toolkit.scheduler.scheduler import MigrationScheduler


def load_config(config_path: str) -> dict:
    """Load and resolve configuration."""
    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    # Resolve environment variables
    config["gitlab"]["private_token"] = os.environ.get(
        "GITLAB_TOKEN", config["gitlab"].get("private_token", "")
    )
    config["github"]["token"] = os.environ.get(
        "GITHUB_TOKEN", config["github"].get("token", "")
    )
    return config


def setup_logging(config: dict):
    """Configure logging."""
    log_config = config.get("logging", {})
    log_file = log_config.get("file", "./logs/migration.log")
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=getattr(logging, log_config.get("level", "INFO")),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(),
        ],
    )


@click.group()
@click.option("--config", default="config.yaml", help="Path to config file")
@click.pass_context
def cli(ctx, config):
    """GitLab to GitHub Migration Toolkit."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config
    if os.path.exists(config):
        ctx.obj["config"] = load_config(config)
        setup_logging(ctx.obj["config"])


@cli.command()
@click.pass_context
def sync(ctx):
    """Run incremental synchronization from GitLab to GitHub."""
    config = ctx.obj["config"]
    service = SyncService(config)
    results = service.run_sync()
    click.echo(f"\nSync completed: {results['synced']}/{results['total']} repositories")
    if results["failed"]:
        click.echo(f"Failed: {len(results['failed'])} repositories")
        for repo in results["failed"]:
            click.echo(f"  - {repo['name']}: {repo['error']}")


@cli.command()
@click.option("--repo", default=None, help="Specific repo to validate")
@click.pass_context
def validate(ctx, repo):
    """Run validation checks on migrated repositories."""
    config = ctx.obj["config"]
    engine = ValidationEngine(config)
    if repo:
        results = engine.validate_repository(repo)
    else:
        results = engine.validate_all()
    engine.print_summary(results)


@cli.command()
@click.option("--repo", default=None, help="Repository to convert (or all if omitted)")
@click.option("--output-dir", default=None, help="Output directory for workflows")
@click.option("--reports/--no-reports", default=True, help="Generate conversion reports")
@click.option("--file", "yaml_file", default=None, help="Convert a local .gitlab-ci.yml file")
@click.pass_context
def convert(ctx, repo, output_dir, reports, yaml_file):
    """Convert GitLab CI pipelines to GitHub Actions workflows.

    Pre-migration conversion with compatibility analysis and validation.
    """
    config = ctx.obj["config"]
    converter = PipelineConverter(config)

    if yaml_file:
        # Convert from local file
        content = Path(yaml_file).read_text()
        name = repo or Path(yaml_file).stem
        result = converter.convert_from_content(content, name)
        if result.success:
            click.echo(f"Converted: {name} ({result.readiness_score.value})")
            click.echo(f"  Jobs: {len(result.workflow.get('jobs', {}))}")
            click.echo(f"  Issues: {len(result.issues)}")
        else:
            click.echo(f"Failed: {result.error}")
    elif repo:
        result = converter.convert(repo, output_dir)
        if result.success:
            click.echo(f"Converted: {result.repo_name}")
            click.echo(f"  Readiness: {result.readiness_score.value}")
            click.echo(f"  Jobs: {len(result.workflow.get('jobs', {}))}")
            click.echo(f"  Issues: {len(result.issues)}")
            click.echo(f"  Files: {', '.join(result.output_files)}")
        else:
            click.echo(f"Conversion failed: {result.error}")
    else:
        results = converter.convert_all()
        summary = converter.get_readiness_summary()
        click.echo(f"\nConversion Summary:")
        click.echo(f"  Total: {summary['total']}")
        click.echo(f"  Fully Automated: {summary.get('fully_automated', 0)}")
        click.echo(f"  Partially Automated: {summary.get('partially_automated', 0)}")
        click.echo(f"  Manual Required: {summary.get('manual_required', 0)}")

    if reports:
        report_paths = converter.generate_reports()
        if report_paths:
            click.echo(f"\nReports generated:")
            for name, path in report_paths.items():
                click.echo(f"  {name}: {path}")


@cli.command()
@click.option("--format", "fmt", default="html", type=click.Choice(["html", "json", "csv"]))
@click.option("--output", default=None, help="Output file path")
@click.pass_context
def report(ctx, fmt, output):
    """Generate migration status report."""
    config = ctx.obj["config"]
    generator = ReportGenerator(config)
    report_path = generator.generate(fmt, output)
    click.echo(f"Report generated: {report_path}")


@cli.command()
@click.option("--interval", default="6h", help="Sync interval (e.g., 6h, 12h, 24h)")
@click.pass_context
def scheduler_start(ctx, interval):
    """Start the migration scheduler."""
    config = ctx.obj["config"]
    sched = MigrationScheduler(config)
    sched.start(interval)


@cli.command(name="run")
@click.pass_context
def run_all(ctx):
    """Run full migration: sync + convert + validate + report."""
    config = ctx.obj["config"]
    logger = logging.getLogger("migration_toolkit")

    # Step 1: Sync
    logger.info("=== Step 1: Synchronization ===")
    service = SyncService(config)
    sync_results = service.run_sync()
    click.echo(f"Sync: {sync_results['synced']}/{sync_results['total']} repos synced")

    # Step 2: Pipeline Conversion
    logger.info("=== Step 2: Pipeline Conversion ===")
    converter = PipelineConverter(config)
    conversion_results = converter.convert_all()
    summary = converter.get_readiness_summary()
    click.echo(
        f"Pipelines: {summary.get('fully_automated', 0)} auto / "
        f"{summary.get('partially_automated', 0)} partial / "
        f"{summary.get('manual_required', 0)} manual"
    )

    # Step 3: Validate
    logger.info("=== Step 3: Validation ===")
    engine = ValidationEngine(config)
    validation_results = engine.validate_all()
    engine.print_summary(validation_results)

    # Step 4: Report
    logger.info("=== Step 4: Report Generation ===")
    generator = ReportGenerator(config)
    report_path = generator.generate(
        config.get("reporting", {}).get("format", "html")
    )
    click.echo(f"\nReport: {report_path}")

    # Pipeline conversion reports
    converter.generate_reports()
    click.echo("Pipeline conversion reports generated.")


@cli.command()
@click.option("--repo", required=True, help="Repository to prepare for cutover")
@click.pass_context
def cutover(ctx, repo):
    """Prepare and validate a repository for pipeline cutover."""
    config = ctx.obj["config"]
    converter = PipelineConverter(config)

    # Convert first
    result = converter.convert(repo)
    if not result.success:
        click.echo(f"Cannot proceed with cutover: {result.error}")
        return

    # Check readiness
    cutover_info = converter.prepare_cutover(repo)
    if cutover_info["ready"]:
        click.echo(f"\nRepository '{repo}' is ready for cutover:")
        click.echo(f"  Readiness: {cutover_info['readiness_score']}")
        click.echo(f"  Workflow files: {len(cutover_info['workflow_files'])}")
        if cutover_info["manual_steps"]:
            click.echo(f"  Manual steps required:")
            for step in cutover_info["manual_steps"]:
                click.echo(f"    - {step}")
        click.echo(f"\nWorkflow files ready at:")
        for f in cutover_info["workflow_files"]:
            click.echo(f"    {f}")
    else:
        click.echo(f"Cutover not ready: {cutover_info.get('error', 'Unknown error')}")


if __name__ == "__main__":
    cli()
