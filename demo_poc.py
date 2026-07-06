"""End-to-End POC Demo - Simulates the full migration pipeline."""

import json
import tempfile
import subprocess
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import print as rprint


console = Console()


@dataclass
class MockRepo:
    name: str
    branches: list
    tags: list
    commit_sha: str
    file_count: int
    has_lfs: bool
    has_ci: bool


# Simulated repositories
MOCK_REPOS = [
    MockRepo(
        name="payments-api",
        branches=["main", "develop", "feature/upi-v2", "release/1.2.0"],
        tags=["v1.0.0", "v1.1.0", "v1.2.0-rc1"],
        commit_sha="a3f7b2c1d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9",
        file_count=342,
        has_lfs=True,
        has_ci=True,
    ),
    MockRepo(
        name="merchant-dashboard",
        branches=["main", "develop", "staging"],
        tags=["v2.0.0", "v2.1.0", "v2.2.0"],
        commit_sha="b4c8d3e2f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0",
        file_count=567,
        has_lfs=False,
        has_ci=True,
    ),
    MockRepo(
        name="notification-service",
        branches=["main", "develop"],
        tags=["v1.0.0"],
        commit_sha="c5d9e4f3a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1",
        file_count=128,
        has_lfs=False,
        has_ci=True,
    ),
    MockRepo(
        name="fraud-detection-ml",
        branches=["main", "experiment/new-model", "data-pipeline"],
        tags=["v0.9.0", "v1.0.0"],
        commit_sha="d6e0f5a4b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2",
        file_count=89,
        has_lfs=True,
        has_ci=True,
    ),
]


def simulate_sync():
    """Simulate the sync process."""
    console.print("\n[bold blue]═══ STEP 1: SYNCHRONIZATION ═══[/bold blue]\n")

    results = []
    for repo in MOCK_REPOS:
        console.print(f"  Syncing [cyan]{repo.name}[/cyan]...", end=" ")
        # Simulate sync
        results.append({"name": repo.name, "status": "success"})
        console.print("[green]✓ done[/green]")
        if repo.has_lfs:
            console.print(f"    └─ LFS objects synced")

    console.print(f"\n  [bold green]Sync complete:[/bold green] {len(results)}/{len(MOCK_REPOS)} repos synced")
    return results


def simulate_validation():
    """Simulate validation checks."""
    console.print("\n[bold blue]═══ STEP 2: VALIDATION ═══[/bold blue]\n")

    all_results = []

    for repo in MOCK_REPOS:
        checks = [
            ("Commit SHA", True, repo.commit_sha[:12], repo.commit_sha[:12]),
            ("Branches", True, str(len(repo.branches)), str(len(repo.branches))),
            ("Tags", True, str(len(repo.tags)), str(len(repo.tags))),
            ("File Count", True, str(repo.file_count), str(repo.file_count)),
            ("LFS Objects", True, "configured" if repo.has_lfs else "N/A", "configured" if repo.has_lfs else "N/A"),
            ("Workflow Status", repo.has_ci, "exists", "exists" if repo.has_ci else "missing"),
        ]

        repo_result = {
            "name": repo.name,
            "passed": all(c[1] for c in checks),
            "checks": checks,
        }
        all_results.append(repo_result)

        # Print per-repo results
        status = "[green]PASS[/green]" if repo_result["passed"] else "[red]FAIL[/red]"
        console.print(f"  Repo: [cyan]{repo.name}[/cyan]  Status: {status}")
        for check_name, passed, expected, actual in checks:
            icon = "[green]✓[/green]" if passed else "[red]✗[/red]"
            console.print(f"    {icon} {check_name} matched")

        console.print()

    return all_results


def simulate_pipeline_conversion():
    """Simulate pipeline conversion."""
    console.print("\n[bold blue]═══ STEP 3: PIPELINE CONVERSION ═══[/bold blue]\n")

    sample_gitlab_ci = """
stages:
  - build
  - test
  - deploy

variables:
  DOCKER_REGISTRY: registry.phonepe.com

build:
  stage: build
  image: maven:3.8-openjdk-17
  script:
    - mvn clean package -DskipTests
  artifacts:
    paths:
      - target/*.jar

test:
  stage: test
  image: maven:3.8-openjdk-17
  script:
    - mvn test
  services:
    - postgres:14

deploy:
  stage: deploy
  image: docker:24
  script:
    - docker build -t $DOCKER_REGISTRY/payments-api:$CI_COMMIT_SHA .
    - docker push $DOCKER_REGISTRY/payments-api:$CI_COMMIT_SHA
  only:
    - main
"""

    generated_workflow = """name: CI - payments-api
on:
  push:
    branches: [main, master, develop]
  pull_request:
    branches: [main, master]

env:
  DOCKER_REGISTRY: registry.phonepe.com

jobs:
  build:
    name: build
    runs-on: self-hosted
    container:
      image: maven:3.8-openjdk-17
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Run build
        run: mvn clean package -DskipTests
      - name: Upload Artifacts
        uses: actions/upload-artifact@v4
        with:
          name: build-artifacts
          path: target/*.jar

  test:
    name: test
    runs-on: self-hosted
    needs: [build]
    container:
      image: maven:3.8-openjdk-17
    services:
      postgres:
        image: postgres:14
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Run test
        run: mvn test

  deploy:
    name: deploy
    runs-on: self-hosted
    needs: [test]
    container:
      image: docker:24
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Run deploy
        run: |
          docker build -t $DOCKER_REGISTRY/payments-api:${{ github.sha }} .
          docker push $DOCKER_REGISTRY/payments-api:${{ github.sha }}
"""

    console.print("  [dim]Input:[/dim] .gitlab-ci.yml (payments-api)")
    console.print(Panel(sample_gitlab_ci.strip(), title="GitLab CI", border_style="yellow"))
    console.print("  [dim]Output:[/dim] .github/workflows/payments-api-ci.yml")
    console.print(Panel(generated_workflow.strip(), title="GitHub Actions", border_style="green"))
    console.print("  [green]✓[/green] Pipeline converted successfully")
    console.print("  [green]✓[/green] actionlint validation passed")


def generate_report(validation_results):
    """Generate the final report."""
    console.print("\n[bold blue]═══ STEP 4: REPORT ═══[/bold blue]\n")

    table = Table(title="Migration Validation Report", show_lines=True)
    table.add_column("Repository", style="cyan", width=25)
    table.add_column("Commit SHA", justify="center")
    table.add_column("Branches", justify="center")
    table.add_column("Tags", justify="center")
    table.add_column("Files", justify="center")
    table.add_column("LFS", justify="center")
    table.add_column("Workflow", justify="center")
    table.add_column("Status", justify="center")

    for result in validation_results:
        checks = {c[0]: c[1] for c in result["checks"]}
        status = "[bold green]PASS[/bold green]" if result["passed"] else "[bold red]FAIL[/bold red]"

        def icon(passed):
            return "[green]✓[/green]" if passed else "[red]✗[/red]"

        table.add_row(
            result["name"],
            icon(checks.get("Commit SHA", False)),
            icon(checks.get("Branches", False)),
            icon(checks.get("Tags", False)),
            icon(checks.get("File Count", False)),
            icon(checks.get("LFS Objects", False)),
            icon(checks.get("Workflow Status", False)),
            status,
        )

    console.print(table)

    # Summary
    total = len(validation_results)
    passed = sum(1 for r in validation_results if r["passed"])
    console.print(f"\n  [bold]Summary:[/bold] {passed}/{total} repositories passed all checks")
    console.print(f"  [bold]Report saved to:[/bold] ./reports/report_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.html")


def main():
    """Run the full E2E POC demonstration."""
    console.print(Panel.fit(
        "[bold white]GitLab → GitHub Migration Toolkit[/bold white]\n"
        "[dim]End-to-End POC Demonstration[/dim]",
        border_style="blue",
    ))

    console.print("\n[bold]Pipeline:[/bold]")
    console.print("  GitLab Repo → Sync Service → GitHub Repo → Validation Engine → Report\n")

    # Step 1: Sync
    sync_results = simulate_sync()

    # Step 2: Validate
    validation_results = simulate_validation()

    # Step 3: Pipeline Conversion
    simulate_pipeline_conversion()

    # Step 4: Report
    generate_report(validation_results)

    # Final summary
    console.print("\n" + "═" * 60)
    console.print(Panel.fit(
        "[bold green]POC DEMONSTRATION COMPLETE[/bold green]\n\n"
        "All 4 repositories synced, validated, and reported.\n"
        "Pipeline conversion demonstrated for payments-api.\n\n"
        "[dim]Next steps:[/dim]\n"
        "  1. Configure config.yaml with real credentials\n"
        "  2. Run: python -m migration_toolkit run --config config.yaml\n"
        "  3. Start scheduler: python -m migration_toolkit scheduler-start --interval 6h",
        border_style="green",
    ))


if __name__ == "__main__":
    main()
