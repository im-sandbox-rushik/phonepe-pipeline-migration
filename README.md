# GitLab → GitHub Migration Toolkit

A production-ready framework for automated synchronization, validation, and **pre-migration pipeline conversion** from GitLab (Self-Managed) to GitHub Enterprise Server (GHES).

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Configure
cp config.example.yaml config.yaml
# Edit config.yaml with your GitLab/GitHub credentials

# Run full migration pipeline (sync + convert + validate + report)
python -m migration_toolkit run --config config.yaml

# Run sync only
python -m migration_toolkit sync --config config.yaml

# Run validation only
python -m migration_toolkit validate --config config.yaml

# Convert all pipelines (pre-migration)
python -m migration_toolkit convert

# Convert a single repo's pipeline
python -m migration_toolkit convert --repo payments-api

# Convert a local .gitlab-ci.yml file
python -m migration_toolkit convert --file .gitlab-ci.yml --repo my-app

# Prepare a repository for cutover
python -m migration_toolkit cutover --repo payments-api

# Generate reports
python -m migration_toolkit report --format html
```

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                  Pre-Migration Phase                       │
├──────────────────────────────────────────────────────────┤
│                                                           │
│  GitLab CI (.gitlab-ci.yml)                              │
│       │                                                   │
│       ▼                                                   │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────┐  │
│  │ CI Parser   │───▶│ Feature      │───▶│ Workflow    │  │
│  │ (includes,  │    │ Mapper       │    │ Generator  │  │
│  │  templates) │    │ (50+ rules)  │    │ (Actions)  │  │
│  └─────────────┘    └──────────────┘    └────────────┘  │
│                                                │          │
│                           ┌────────────────────┤          │
│                           ▼                    ▼          │
│                    ┌────────────┐      ┌────────────┐    │
│                    │ Validator  │      │ Analyzer   │    │
│                    │(syntax,deps│      │(readiness, │    │
│                    │ actionlint)│      │ compat)    │    │
│                    └────────────┘      └────────────┘    │
│                           │                    │          │
│                           └────────┬───────────┘          │
│                                    ▼                      │
│                            ┌─────────────┐               │
│                            │  Reports    │               │
│                            │ (7 types)   │               │
│                            └─────────────┘               │
└──────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────┐
│                    Cutover Phase                           │
├──────────────────────────────────────────────────────────┤
│                                                           │
│  GitLab Repo ──▶ Sync Service ──▶ GitHub Repo            │
│                  (incremental)     + .github/workflows    │
│                       │                                   │
│                       ▼                                   │
│               Validation Engine ──▶ Report                │
│               (6 checks)                                  │
└──────────────────────────────────────────────────────────┘
```

## Modules

### Pipeline Converter (Pre-Migration)

The pipeline converter framework converts GitLab CI/CD pipelines to GitHub Actions **before** repository migration:

| Component | Description |
|-----------|-------------|
| `parser.py` | Parses `.gitlab-ci.yml` with include resolution, template inheritance, defaults |
| `mapper.py` | Maps 50+ GitLab CI features to GitHub Actions equivalents |
| `generator.py` | Generates workflow YAML, reusable workflows, composite actions |
| `analyzer.py` | Compatibility analysis, readiness scoring, challenge identification |
| `workflow_validator.py` | Validates syntax, dependencies, secrets, action pinning |
| `reports.py` | 7 report types (conversion, compatibility, readiness, etc.) |
| `models.py` | Data models for pipeline, jobs, results, readiness |

### Other Modules

- **sync_engine/** - Incremental GitLab → GitHub synchronization with LFS
- **validation_engine/** - 6-check repository validation (SHA, branches, tags, LFS, files, workflows)
- **scheduler/** - Periodic execution (6h/12h/24h intervals)
- **reporting/** - HTML/JSON/CSV migration reports

## Pipeline Conversion Features

### Supported Conversions

| GitLab CI Feature | GitHub Actions Equivalent | Support |
|-------------------|---------------------------|---------|
| stages | jobs with `needs` | ✅ Full |
| jobs + scripts | jobs + `run` steps | ✅ Full |
| variables | `env` | ✅ Full |
| image/container | `container` | ✅ Full |
| services | `services` | ✅ Full |
| artifacts | `actions/upload-artifact` | ✅ Full |
| cache | `actions/cache` | ✅ Full |
| needs/dependencies | `needs` | ✅ Full |
| parallel:matrix | `strategy.matrix` | ✅ Full |
| environment | `environment` | ✅ Full |
| timeout | `timeout-minutes` | ✅ Full |
| resource_group | `concurrency` | ✅ Full |
| interruptible | `concurrency.cancel-in-progress` | ✅ Full |
| extends/templates | Resolved inline | ✅ Full |
| release | `softprops/action-gh-release` | ✅ Full |
| rules (basic) | `if` conditions | ⚠️ Partial |
| only/except | trigger filters | ⚠️ Partial |
| when:manual | `workflow_dispatch` / env protection | ⚠️ Partial |
| runner tags | `runs-on` labels | ⚠️ Partial |
| include:local | reusable workflows | ⚠️ Partial |
| child pipelines | `workflow_call` | ⚠️ Partial |
| retry | `nick-fields/retry` action | ⚠️ Partial |
| Docker-in-Docker | docker actions | ⚠️ Partial |
| multi-project triggers | `repository_dispatch` | 🔧 Manual |
| dynamic pipelines | dynamic matrix | 🔧 Manual |
| include:template | starter workflows | 🔧 Manual |

### Readiness Scoring

Each repository receives a migration readiness score:

- **Fully Automated** — 90%+ jobs convert cleanly, no blockers
- **Partially Automated** — 70%+ jobs convert, some manual steps
- **Manual Intervention Required** — Significant unsupported features

### Reports Generated

1. **Conversion Report** — What was converted, success/failure per repo
2. **Compatibility Report** — Feature matrix per repository
3. **Unsupported Feature Report** — Features that can't be auto-converted
4. **Manual Intervention Report** — Specific actions needed
5. **Validation Report** — Workflow syntax/schema validation results
6. **Readiness Report** — Per-repo readiness scores with effort estimates
7. **Summary Report** — Executive overview with recommendations

## Migration Strategy

1. **Discover** — Scan all GitLab projects for `.gitlab-ci.yml`
2. **Parse** — Deep parse including includes, templates, extends
3. **Analyze** — Identify compatibility issues and readiness
4. **Convert** — Generate GitHub Actions workflows
5. **Validate** — Syntax check, dependency graph, actionlint
6. **Store** — Write workflows to staging (not enabled)
7. **Sync** — Incremental repo sync during migration window
8. **Cutover** — Commit workflows to `.github/workflows`
9. **Verify** — Post-cutover validation
10. **Disable** — Turn off GitLab pipelines

## Scheduler

```bash
# Start scheduler (runs every 6 hours)
python -m migration_toolkit scheduler_start --interval 6h
```
