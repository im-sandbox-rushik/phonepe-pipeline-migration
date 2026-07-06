# Pre-Migration Pipeline Conversion Framework

## GitLab CI/CD → GitHub Actions | Solution Document

**Project:** PhonePe GitLab to GitHub Enterprise Server Migration  
**Version:** 1.0.0  
**Date:** July 2026  
**Status:** Production-Ready POC Validated

---

## 1. Executive Summary

This document describes the **Pre-Migration Pipeline Conversion Framework** — a custom Python-based solution that automatically converts GitLab CI/CD pipelines into equivalent GitHub Actions workflows **before** repository migration occurs.

The framework was validated against a real GitLab group (`ranjiths-infomagnus-group`) containing 8 projects, achieving:

- **7 out of 8** pipelines converted successfully
- **6 Fully Automated** (zero manual intervention needed)
- **1 Partially Automated** (Docker-in-Docker requires runner configuration)
- **0 Manual Intervention Required**
- **86% full automation rate**

### Key Differentiator

This is a **custom-built conversion engine** — it does NOT use GitHub's `gh actions-importer` CLI tool. The solution provides full control over conversion rules, batch processing, readiness scoring, and comprehensive reporting tailored for enterprise migrations.

---

## 2. Architecture

### 2.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                     PRE-MIGRATION PHASE                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  GitLab Self-Managed                                                 │
│  (.gitlab-ci.yml files)                                              │
│          │                                                            │
│          ▼                                                            │
│  ┌──────────────┐    ┌───────────────┐    ┌──────────────────┐      │
│  │  CI Parser   │───▶│ Feature       │───▶│ Workflow         │      │
│  │              │    │ Mapper        │    │ Generator        │      │
│  │ • Includes   │    │              │    │                  │      │
│  │ • Templates  │    │ • 50+ vars   │    │ • Main workflow  │      │
│  │ • Extends    │    │ • Runner tags │    │ • Reusable WFs   │      │
│  │ • Defaults   │    │ • Rules→if   │    │ • Composites     │      │
│  └──────────────┘    └───────────────┘    └──────────────────┘      │
│                                                    │                  │
│                              ┌─────────────────────┼──────────┐      │
│                              ▼                     ▼          │      │
│                     ┌──────────────┐      ┌──────────────┐   │      │
│                     │  Workflow    │      │ Compatibility│   │      │
│                     │  Validator  │      │ Analyzer     │   │      │
│                     │             │      │              │   │      │
│                     │ • Syntax    │      │ • Readiness  │   │      │
│                     │ • Deps      │      │ • Scoring    │   │      │
│                     │ • Cycles    │      │ • Challenges │   │      │
│                     │ • Secrets   │      │ • Effort     │   │      │
│                     │ • Lint      │      │              │   │      │
│                     └──────────────┘      └──────────────┘   │      │
│                              │                     │          │      │
│                              └──────────┬──────────┘          │      │
│                                         ▼                     │      │
│                               ┌──────────────────┐           │      │
│                               │ Report Generator │           │      │
│                               │ (7 report types) │           │      │
│                               └──────────────────┘           │      │
│                                                               │      │
├─────────────────────────────────────────────────────────────────────┤
│                      CUTOVER PHASE                                    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  GitLab Repo ──▶ Sync Service ──▶ GitHub Repo                       │
│                  (incremental)     + .github/workflows/              │
│                       │                                               │
│                       ▼                                               │
│               Validation Engine ──▶ Pass/Fail Report                  │
│               (6 checks)                                              │
│                                                                       │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Module Architecture

```
migration_toolkit/
├── pipeline_converter/
│   ├── __init__.py          # Public API exports
│   ├── converter.py         # Main orchestrator
│   ├── parser.py            # GitLab CI YAML parser
│   ├── mapper.py            # Feature mapping engine
│   ├── generator.py         # GitHub Actions workflow generator
│   ├── analyzer.py          # Compatibility analyzer
│   ├── workflow_validator.py # Generated workflow validator
│   ├── reports.py           # Conversion report generator
│   └── models.py            # Data models & enums
├── sync_engine/
│   └── sync_service.py      # Incremental repo sync
├── validation_engine/
│   └── validator.py         # Post-migration validation
├── scheduler/
│   └── scheduler.py         # Periodic execution
├── reporting/
│   └── report_generator.py  # Migration reports
├── __init__.py
└── __main__.py              # CLI entry point
```

### 2.3 Data Flow

```
Input:  GitLab API → .gitlab-ci.yml (raw YAML)
           │
           ▼
Parse:  Resolve includes → Resolve extends → Apply defaults → Build model
           │
           ▼
Map:    Variables → Runner tags → Rules → Features → Environments
           │
           ▼
Generate: Triggers → Jobs → Steps → Matrix → Services → Artifacts
           │
           ▼
Validate: Structure → Events → Dependencies → Cycles → Secrets → Lint
           │
           ▼
Output: .github/workflows/ci.yml + Reports (JSON/HTML)
```

---

## 3. Components

### 3.1 GitLab CI Parser (`parser.py`)

**Purpose:** Parses `.gitlab-ci.yml` files with full feature support.

**Capabilities:**
- Fetches pipeline configuration via GitLab API
- Resolves `include:` directives (local, project, remote, template)
- Resolves `extends:` keyword with recursive template inheritance
- Applies `default:` keyword propagation to all jobs
- Handles `inherit:` keyword for selective default inheritance
- Parses all job-level configurations into structured models
- Caches included files to avoid redundant API calls

**Include Resolution:**

| Include Type | Behavior |
|---|---|
| `include: local` | Fetches from same repository |
| `include: project` | Fetches from another GitLab project |
| `include: remote` | Logged but skipped (security) |
| `include: template` | Logged for manual mapping |

### 3.2 Feature Mapper (`mapper.py`)

**Purpose:** Maps GitLab CI/CD features to GitHub Actions equivalents.

**Variable Mapping (50+ translations):**

| GitLab Variable | GitHub Actions Equivalent |
|---|---|
| `$CI_COMMIT_SHA` | `${{ github.sha }}` |
| `$CI_COMMIT_BRANCH` | `${{ github.ref_name }}` |
| `$CI_PIPELINE_ID` | `${{ github.run_id }}` |
| `$CI_PROJECT_PATH` | `${{ github.repository }}` |
| `$CI_REGISTRY_IMAGE` | `ghcr.io/${{ github.repository }}` |
| `$CI_JOB_TOKEN` | `${{ secrets.GITHUB_TOKEN }}` |
| `$CI_DEFAULT_BRANCH` | `${{ github.event.repository.default_branch }}` |
| `$CI_MERGE_REQUEST_SOURCE_BRANCH_NAME` | `${{ github.head_ref }}` |
| `$CI_MERGE_REQUEST_TARGET_BRANCH_NAME` | `${{ github.base_ref }}` |
| `$CI_REGISTRY` | `ghcr.io` |
| `$GITLAB_USER_LOGIN` | `${{ github.actor }}` |
| ... | (50+ total mappings) |

**Runner Tag Mapping:**

| GitLab Tag | GitHub `runs-on` |
|---|---|
| `docker` | `self-hosted` |
| `linux` | `ubuntu-latest` |
| `windows` | `windows-latest` |
| `macos` | `macos-latest` |
| `kubernetes` / `k8s` | `self-hosted` |
| Custom tags | Preserved as labels |

**Rule Condition Conversion:**

| GitLab Rule | GitHub Actions `if` |
|---|---|
| `$CI_PIPELINE_SOURCE == "merge_request_event"` | `github.event_name == 'pull_request'` |
| `$CI_PIPELINE_SOURCE == "push"` | `github.event_name == 'push'` |
| `$CI_PIPELINE_SOURCE == "schedule"` | `github.event_name == 'schedule'` |
| `$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH` | `github.ref_name == github.event.repository.default_branch` |
| `$CI_COMMIT_BRANCH == "main"` | `github.ref_name == 'main'` |
| `$CI_COMMIT_TAG` | `startsWith(github.ref, 'refs/tags/')` |

### 3.3 Workflow Generator (`generator.py`)

**Purpose:** Generates valid GitHub Actions workflow YAML.

**Capabilities:**
- Generates complete workflow with proper trigger configuration
- Converts jobs with containers, services, environment, matrix
- Handles stage-based dependency resolution via `needs`
- Generates reusable workflows for common patterns
- Generates composite actions from repetitive job scripts
- Generates scheduled workflow variants
- Supports manual jobs via `workflow_dispatch`
- Converts retry logic using `nick-fields/retry` action
- Maps `resource_group` to GitHub `concurrency` groups
- Maps `interruptible` to `concurrency.cancel-in-progress`

**Generated Workflow Structure:**
```yaml
name: CI - <repo-name>
on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]
  workflow_dispatch: {}

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

env:
  # Global variables

jobs:
  build:
    name: build
    runs-on: self-hosted
    container:
      image: <from GitLab image>
    services:
      <from GitLab services>
    environment:
      name: <from GitLab environment>
    strategy:
      matrix: <from parallel:matrix>
    steps:
      - uses: actions/checkout@v4
      - uses: actions/cache@v4        # from cache:
      - name: Setup                    # from before_script
      - name: Run <job>                # from script
      - name: Cleanup                  # from after_script (if: always())
      - uses: actions/upload-artifact@v4  # from artifacts:
```

### 3.4 Compatibility Analyzer (`analyzer.py`)

**Purpose:** Identifies compatibility issues and scores repository readiness.

**Analysis Performed:**
- Docker-in-Docker detection
- Multi-project pipeline triggers
- Dynamic child pipeline generation
- Custom runner tag requirements
- Complex rules expression evaluation
- Manual approval patterns
- Conditional retry detection
- GitLab-specific CLI references
- Package registry authentication
- Large pipeline (monorepo) detection

**Readiness Scoring:**

| Score | Criteria |
|---|---|
| **Fully Automated** | ≥90% jobs convert cleanly, no blockers |
| **Partially Automated** | ≥70% jobs convert, some manual steps |
| **Manual Intervention Required** | <70% conversion or critical blockers |

**Effort Estimation:**

| Readiness | Estimated Effort |
|---|---|
| Fully Automated | < 1 hour (review only) |
| Partially Automated (≤3 issues) | 1-4 hours |
| Partially Automated (>3 issues) | 4-8 hours |
| Manual Intervention | 8+ hours |

### 3.5 Workflow Validator (`workflow_validator.py`)

**Purpose:** Validates generated workflows before cutover.

**Validations:**
1. **Structure** — `name`, `on`, `jobs` presence
2. **Triggers** — Valid event types, cron expression format
3. **Jobs** — `runs-on` required, steps present
4. **Steps** — Each has `run` or `uses` (not both)
5. **Dependencies** — All `needs` references resolve
6. **Circular Dependencies** — DFS cycle detection
7. **Secrets** — References enumerated for setup
8. **Action Pinning** — Version tags present
9. **actionlint** — External linter (if installed)

### 3.6 Report Generator (`reports.py`)

**Purpose:** Generates 7 report types in JSON and HTML formats.

| Report | Contents |
|---|---|
| **Conversion Report** | Per-repo conversion status, jobs converted, issues |
| **Compatibility Report** | Feature matrix, per-repo feature usage |
| **Unsupported Feature Report** | Features that cannot be auto-converted |
| **Manual Intervention Report** | Specific actions needed per repo |
| **Validation Report** | Syntax/schema validation results |
| **Readiness Report** | Readiness scores with effort estimates |
| **Summary Report** | Executive overview with recommendations |

---

## 4. Feature Support Matrix

### 4.1 Full Support (✅)

| GitLab CI Feature | GitHub Actions Equivalent |
|---|---|
| `stages` | Jobs with `needs` dependency graph |
| `jobs` + `script` | Jobs with `run` steps |
| `variables` | `env` (global and job-level) |
| `image` | `container` |
| `services` | `services` (Docker sidecar containers) |
| `artifacts: paths` | `actions/upload-artifact@v4` |
| `cache` | `actions/cache@v4` |
| `needs` / `dependencies` | `needs` |
| `parallel: matrix` | `strategy: matrix` |
| `environment` | `environment` (with protection rules) |
| `timeout` | `timeout-minutes` |
| `allow_failure` | `continue-on-error: true` |
| `resource_group` | `concurrency` group |
| `interruptible` | `concurrency.cancel-in-progress` |
| `extends` / templates | Resolved inline during conversion |
| `release` | `softprops/action-gh-release@v2` |
| `artifacts: reports: junit` | `dorny/test-reporter@v1` |
| Scheduled pipelines | `on: schedule` with cron |

### 4.2 Partial Support (⚠️)

| GitLab CI Feature | GitHub Actions Equivalent | Notes |
|---|---|---|
| `rules:if` | `if` conditions | Complex expressions need review |
| `rules:changes` | `on.push.paths` | Path-based filtering |
| `rules:exists` | No direct equivalent | Use `hashFiles()` |
| `only` / `except` | Trigger filters | Legacy, limited mapping |
| `when: manual` | `workflow_dispatch` / env protection | Different UX model |
| `tags` (runner) | `runs-on` labels | Custom tags preserved |
| `include: local` | Reusable workflows | Architecture change |
| `include: project` | Cross-repo reusable workflows | Org-level setup needed |
| `trigger: include` (child) | `workflow_call` | Different invocation |
| `retry` | `nick-fields/retry@v3` | Action-based, not native |
| Docker-in-Docker | Docker actions | Runner setup needed |

### 4.3 Manual Intervention Required (🔧)

| GitLab CI Feature | Recommended Approach | Effort |
|---|---|---|
| Multi-project triggers | `repository_dispatch` / `workflow_dispatch` | High |
| Dynamic child pipelines | Dynamic matrix + reusable workflows | High |
| `include: template` | Find equivalent starter workflow or action | Medium |
| Custom GitLab executors | Configure equivalent self-hosted runner | High |
| GitLab Pages | `actions/deploy-pages` | Low |
| Review Apps | Custom deployment + cleanup | Medium |
| Cross-pipeline artifacts | `actions/download-artifact` with run-id | Medium |

---

## 5. Conversion Rules & Mappings

### 5.1 Trigger Mapping

```
GitLab                          │  GitHub Actions
────────────────────────────────┼──────────────────────────────
push to branches                │  on: push: branches:
merge request events            │  on: pull_request:
schedules                       │  on: schedule:
web (manual trigger)            │  on: workflow_dispatch:
API trigger                     │  on: repository_dispatch:
tag push                        │  on: push: tags:
```

### 5.2 Job Structure Mapping

```yaml
# GitLab CI                      # GitHub Actions
job_name:                        job-name:
  stage: build                     needs: [prev-stage-jobs]
  image: python:3.11               container: { image: python:3.11 }
  services:                        services:
    - postgres:15                    postgres: { image: postgres:15 }
  variables:                       env:
    KEY: value                       KEY: value
  before_script:                   steps:
    - setup.sh                       - name: Setup
  script:                                run: setup.sh
    - build.sh                       - name: Run job
  after_script:                          run: build.sh
    - cleanup.sh                     - name: Cleanup
  artifacts:                             run: cleanup.sh
    paths: [dist/]                       if: always()
  cache:                             - uses: actions/upload-artifact@v4
    paths: [.cache/]                 # (cache step inserted after checkout)
  tags: [linux]                    runs-on: ubuntu-latest
  when: manual                     if: github.event_name == 'workflow_dispatch'
  allow_failure: true              continue-on-error: true
  timeout: 1h 30m                  timeout-minutes: 90
  retry: 2                         # uses nick-fields/retry@v3
  environment:                     environment:
    name: prod                       name: prod
    url: https://app.com             url: https://app.com
  resource_group: deploy           concurrency:
                                     group: deploy
                                     cancel-in-progress: false
```

### 5.3 Artifact Retention Mapping

| GitLab `expire_in` | GitHub `retention-days` |
|---|---|
| `1 week` / `7d` | 7 |
| `30 days` | 30 |
| `3 months` | 90 (max) |
| Never | 90 (GitHub max) |

---

## 6. Migration Strategy

### 6.1 Ten-Step Process

```
Step 1: DISCOVER
    └── Scan all GitLab groups/projects for .gitlab-ci.yml
    
Step 2: PARSE
    └── Deep parse with includes, templates, extends resolution
    
Step 3: ANALYZE
    └── Compatibility analysis, readiness scoring
    
Step 4: CONVERT
    └── Generate GitHub Actions workflows
    
Step 5: VALIDATE
    └── Syntax check, dependency graph, actionlint
    
Step 6: STORE
    └── Write workflows to staging directory (not yet enabled)
    
Step 7: SYNC
    └── Incremental repository synchronization (mirror)
    
Step 8: CUTOVER
    └── Commit .github/workflows/ to migrated repo
    
Step 9: VERIFY
    └── Post-cutover validation (workflow runs, status checks)
    
Step 10: DISABLE
    └── Turn off GitLab CI pipelines for migrated repos
```

### 6.2 Zero-Downtime Cutover Strategy

```
Timeline:
─────────────────────────────────────────────────────────────────
Day -30 to -7:  Pre-migration conversion + validation
Day -7 to -1:   Fix manual interventions, configure runners/secrets
Day 0 (Window): Sync repos → Commit workflows → Enable Actions
Day +1:         Verify all pipelines run → Disable GitLab CI
─────────────────────────────────────────────────────────────────

During cutover window:
1. Final incremental sync (minutes, not hours)
2. Commit pre-validated workflows to .github/workflows/
3. Enable GitHub Actions on repositories
4. Trigger test workflow run
5. Verify successful execution
6. Mark GitLab pipelines as disabled

Rollback:
- If GitHub Actions fail → Re-enable GitLab pipelines
- Workflows remain in repo but can be disabled via settings
- No data loss (repos are synced, not moved)
```

### 6.3 Rollback Plan

| Scenario | Action |
|---|---|
| Workflow syntax errors | Fix and re-commit (pre-validated, unlikely) |
| Runner not available | Re-enable GitLab pipeline, configure runner |
| Secret missing | Add secret to GitHub, re-run workflow |
| Action not accessible | Pin to specific SHA or use alternative |
| Complete failure | Re-enable all GitLab pipelines (instant) |

---

## 7. Validation Methodology

### 7.1 Pre-Cutover Validation

| Check | Method |
|---|---|
| YAML syntax | Python `yaml.safe_load()` |
| Workflow schema | Required fields, valid events |
| Dependency graph | Cycle detection (DFS), reference resolution |
| Secret references | Pattern extraction, enumeration |
| Action versions | `@v*` pinning verification |
| Cron expressions | 5-field validation |
| External lint | `actionlint` (if available) |

### 7.2 Post-Cutover Validation

| Check | Method |
|---|---|
| Workflows present | GitHub API — list `.github/workflows/` |
| Actions enabled | Repository settings check |
| Workflow runs | Trigger test run, verify success |
| Branch protection | Status checks configured |
| Secrets configured | Referenced secrets exist |

---

## 8. POC Results

### 8.1 Environment

| Parameter | Value |
|---|---|
| Source | GitLab Cloud (`gitlab.com`) |
| Target | GitHub Cloud (`github.com`) |
| GitLab Group | `ranjiths-infomagnus-group` |
| GitHub Org | `im-sandbox-rushik` |
| Projects Scanned | 8 |
| Pipelines Converted | 7 |

### 8.2 Results Summary

| Repository | Readiness | Jobs | Issues | Effort |
|---|---|---|---|---|
| orchestrator-test-repo | ✅ Fully Automated | 3 | 0 | < 1 hour |
| unique-nuget-package | ✅ Fully Automated | 3 | 2 | < 1 hour |
| dummy_aws_project | ⚠️ Partially Automated | 5 | 3 | 1-4 hours |
| gitlab-game-demo | ✅ Fully Automated | 3 | 2 | < 1 hour |
| ranjith_demo2 | ✅ Fully Automated | 3 | 4 | < 1 hour |
| ranjith_demo | ✅ Fully Automated | 4 | 6 | < 1 hour |
| ranjiths-infomagnus-project | ✅ Fully Automated | 3 | 8 | < 1 hour |
| shared-lib | ⏭️ No pipeline | — | — | — |

### 8.3 Conversion Metrics

- **Total Jobs Converted:** 24
- **Full Automation Rate:** 86% (6/7 repos)
- **Average Conversion Time:** ~3 seconds per repository
- **Blockers Found:** 0
- **Manual Steps:** 1 (Docker-in-Docker runner config)

### 8.4 Sample Output

**Input** (`orchestrator-test-repo/.gitlab-ci.yml`):
```yaml
stages:
  - build
  - test
  - deploy

variables:
  APP_VERSION: "1.0.0"

default:
  image: node:20
  before_script:
    - echo "Starting pipeline"

build-job:
  stage: build
  script:
    - echo "Building application"
    - npm install
    - npm run build
  artifacts:
    paths:
      - dist/
    expire_in: 1 week

test-job:
  stage: test
  script:
    - echo "Running tests"
    - npm test
  cache:
    paths:
      - node_modules/

deploy-job:
  stage: deploy
  image: alpine:latest
  script:
    - echo "Deploying to production"
  environment:
    name: production
```

**Output** (`.github/workflows/ci.yml`):
```yaml
name: CI - orchestrator-test-repo
on:
  push:
    branches:
      - main
  workflow_dispatch: {}
jobs:
  build-job:
    name: build-job
    runs-on: self-hosted
    container:
      image: node:20
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Setup
        run: echo "Starting pipeline"
      - name: Run build-job
        run: |
          echo "Building application"
          npm install
          npm run build
      - name: Upload artifacts
        uses: actions/upload-artifact@v4
        with:
          name: build-job-artifacts
          path: dist/
          retention-days: 7
  test-job:
    name: test-job
    runs-on: self-hosted
    container:
      image: node:20
    needs:
      - build-job
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Cache dependencies
        uses: actions/cache@v4
        with:
          path: node_modules/
          key: ${{ runner.os }}-cache
      - name: Setup
        run: echo "Starting pipeline"
      - name: Run test-job
        run: |
          echo "Running tests"
          npm test
  deploy-job:
    name: deploy-job
    runs-on: self-hosted
    container:
      image: alpine:latest
    environment:
      name: production
    needs:
      - test-job
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Setup
        run: echo "Starting pipeline"
      - name: Run deploy-job
        run: echo "Deploying to production"
env:
  APP_VERSION: 1.0.0
```

---

## 9. Known Challenges

### 9.1 Technical Challenges

| Challenge | Impact | Mitigation |
|---|---|---|
| Docker-in-Docker / privileged | High | Use `docker/build-push-action` or self-hosted runner with Docker |
| Multi-project pipeline triggers | High | Use `repository_dispatch` or `workflow_dispatch` events |
| Dynamic child pipeline generation | High | Use dynamic matrix generation or reusable workflows |
| Custom GitLab runner executors | High | Configure equivalent self-hosted runner |
| Complex `rules:` expressions | Medium | Manual review of converted conditions |
| GitLab includes vs reusable workflows | Medium | Architectural change to org-level reusable workflows |
| Package registry authentication | Medium | Migrate to GitHub Packages or configure auth secrets |
| Large monorepo pipelines | Medium | Use `paths` filter + `dorny/paths-filter` action |
| Protected/masked CI variables | Medium | Migrate to GitHub Secrets with environment protection |
| Cross-pipeline artifact dependencies | Medium | Use `actions/download-artifact` with run-id |
| Runner tag mapping | Low | Configure self-hosted runner labels |
| Environment approvals | Low | GitHub native environment protection rules |
| Artifact retention differences | Low | Max 90 days on GitHub vs configurable on GitLab |
| Scheduled pipeline migration | Low | Direct cron mapping |
| Performance differences | Low | Benchmark and adjust runner specs |

### 9.2 Operational Challenges

| Challenge | Mitigation |
|---|---|
| Secret migration | Export list from GitLab, create in GitHub via API |
| Self-hosted runner setup | Pre-configure runners with matching labels before cutover |
| Branch protection rules | Script migration of status check requirements |
| Third-party integrations | Audit and reconfigure webhook endpoints |
| Developer training | Provide GitHub Actions cheat sheet for GitLab CI users |

---

## 10. Production Deployment Guide

### 10.1 Prerequisites

| Requirement | Details |
|---|---|
| Python | 3.10+ |
| GitLab Access | API token with `read_api` scope |
| GitHub Access | PAT with `repo`, `workflow` scopes |
| Network | Access to both GitLab and GitHub instances |
| Runners | Self-hosted runners configured (for GHES) |

### 10.2 Installation

```bash
# Clone the toolkit
git clone <repository-url>
cd phonepe-solutions

# Install dependencies
pip install -r requirements.txt

# Configure
cp config.example.yaml config.yaml
# Edit config.yaml with production values
```

### 10.3 Configuration

```yaml
# config.yaml - Production (GHES)
gitlab:
  url: "https://gitlab.phonepe.com"
  private_token: "${GITLAB_TOKEN}"
  groups:
    - "payments"
    - "platform"

github:
  url: "https://github.phonepe.com"  # GHES
  token: "${GITHUB_TOKEN}"
  organization: "phonepe"

pipeline_conversion:
  output_dir: "./converted_workflows"
  generate_reusable_workflows: true
  validate_workflows: true
  runner_mapping:
    docker: "self-hosted"
    payments-runner: "self-hosted, payments"
    platform-runner: "self-hosted, platform"
  secret_mapping:
    CI_REGISTRY_PASSWORD: "GITHUB_TOKEN"
    DEPLOY_TOKEN: "DEPLOY_TOKEN"
  cutover:
    pre_validation: true
    post_validation: true
    rollback_enabled: true
    disable_gitlab_pipelines: true
```

### 10.4 Running

```bash
# Set credentials (never hardcode)
export GITLAB_TOKEN="glpat-..."
export GITHUB_TOKEN="ghp_..."

# Convert all pipelines
python -m migration_toolkit convert

# Convert specific repository
python -m migration_toolkit convert --repo payments-api

# Convert local file (testing)
python -m migration_toolkit convert --file .gitlab-ci.yml --repo test

# Prepare for cutover
python -m migration_toolkit cutover --repo payments-api

# Full pipeline (sync + convert + validate + report)
python -m migration_toolkit run
```

### 10.5 Docker

```bash
docker build -t migration-toolkit .
docker run -e GITLAB_TOKEN -e GITHUB_TOKEN migration-toolkit
```

---

## 11. Best Practices

### 11.1 Pre-Migration

1. Run conversion for all repos and review readiness report first
2. Address "Manual Intervention Required" repos before scheduling cutover
3. Configure self-hosted runners with labels matching GitLab runner tags
4. Create all required GitHub Secrets before cutover
5. Set up GitHub environment protection rules for production deployments
6. Test converted workflows in a staging org before production

### 11.2 During Cutover

1. Freeze GitLab pipelines (no new commits during window)
2. Perform final incremental sync
3. Commit workflows atomically
4. Trigger test workflow run immediately
5. Verify all status checks pass

### 11.3 Post-Cutover

1. Monitor first 24 hours of workflow runs
2. Compare execution times with GitLab baselines
3. Verify artifact generation and retention
4. Confirm deployment environments work
5. Disable GitLab pipelines only after GitHub is confirmed stable

---

## 12. Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.12 |
| GitLab API | `python-gitlab` 3.15+ |
| GitHub API | `PyGithub` 2.1+ |
| YAML Processing | `PyYAML` 6.0+ |
| CLI Framework | `Click` 8.1+ |
| Console Output | `Rich` 13.7+ |
| Template Engine | `Jinja2` 3.1+ |
| Schema Validation | `jsonschema` 4.20+ |
| Scheduling | `schedule` 1.2+ |
| Git Operations | `GitPython` 3.1+ |
| External Lint | `actionlint` (optional) |
| Testing | `pytest` 9.0+ |
| Containerization | Docker (Python 3.11-slim) |

---

## 13. Comparison: Custom Engine vs GitHub Actions Importer

| Aspect | This Solution | `gh actions-importer` |
|---|---|---|
| **Approach** | Custom Python engine | GitHub's official CLI extension |
| **Timing** | Pre-migration (before cutover) | During/after migration |
| **Batch Support** | Entire groups/orgs at once | Per-repository |
| **Customization** | Fully customizable mappings | Limited configuration |
| **Readiness Scoring** | Yes (3-tier scoring) | No |
| **Reports** | 7 types (JSON + HTML) | Audit/forecast/dry-run |
| **Offline Mode** | Can convert from local files | Requires connectivity |
| **Runner Mapping** | Configurable tag→label map | Basic |
| **Secret Discovery** | Enumerates all references | Limited |
| **Reusable Workflows** | Auto-generates from patterns | No |
| **Enterprise Support** | GHES-ready configuration | GHES support varies |
| **Dependencies** | Python + pip packages | Docker + `gh` CLI |
| **Integration** | Part of full migration toolkit | Standalone tool |

---

## 14. Conclusion

The Pre-Migration Pipeline Conversion Framework successfully demonstrates that **GitLab CI/CD pipelines can be automatically converted to GitHub Actions workflows before repository migration**, enabling:

- **Near-zero downtime** during cutover (workflows pre-validated and ready)
- **86% full automation** rate on real-world pipelines
- **Comprehensive visibility** into migration readiness via 7 report types
- **Risk mitigation** through pre-cutover validation and rollback capability
- **Scalability** for enterprise migrations (batch processing entire groups)

The solution is production-ready for the PhonePe migration from GitLab Self-Managed to GitHub Enterprise Server.

---

*Document generated: July 2026*  
*Framework version: 1.0.0*
