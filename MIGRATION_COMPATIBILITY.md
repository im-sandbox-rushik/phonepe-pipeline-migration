# GitLab CI/CD → GitHub Actions: Migration Compatibility Reference

## Components That CANNOT Auto-Migrate (No Equivalent)

| # | GitLab Feature | Impact | Why It Fails |
|---|---|---|---|
| 1 | Dynamic child pipelines (`trigger: include` with artifact) | CRITICAL | No runtime-generated workflow YAML |
| 2 | Multi-project pipelines (`trigger: project: other/repo`) | CRITICAL | No native cross-repo pipeline orchestration |
| 3 | `include: template` (e.g., Auto-DevOps, SAST) | HIGH | GitLab templates are proprietary with no 1:1 mapping |
| 4 | Docker-in-Docker (`services: docker:dind`) | HIGH | Privileged mode not available on GitHub-hosted runners |
| 5 | Custom executors (SSH, VirtualBox, custom) | HIGH | SSH/VirtualBox/custom executors have no GitHub equivalent |
| 6 | `rules: exists` (run job only if file exists) | MEDIUM | No file-existence check in workflow `if` |
| 7 | `rules: if` with regex (`=~` operator) | MEDIUM | GitHub expressions don't support regex |
| 8 | Cross-pipeline artifact passing | MEDIUM | Artifacts scoped to single workflow run |
| 9 | Review Apps with `auto_stop_in` | MEDIUM | No dynamic environment lifecycle/TTL |
| 10 | `CI_JOB_TOKEN` for GitLab registry | MEDIUM | Different auth model for package registry |
| 11 | Conditional retry (`retry: when: [runner_system_failure]`) | MEDIUM | No native retry, no conditional retry |
| 12 | `resource_group` with queuing | MEDIUM | GitHub concurrency cancels, doesn't queue |
| 13 | `when: delayed` (timed delay) | LOW | No native job delay mechanism |
| 14 | `when: manual` with "play" button | LOW | No per-job manual trigger in workflow UI |
| 15 | Artifact retention > 90 days | LOW | GitHub hard limit is 90 days |
| 16 | `coverage:` regex (inline parsing) | LOW | No native coverage regex extraction |
| 17 | Merge train pipelines | LOW | GitHub merge queues work differently |
| 18 | `environment: on_stop` (cleanup job) | LOW | No auto-trigger of cleanup on stop |
| 19 | `inherit: variables: false` | LOW | No selective variable inheritance block |
| 20 | `interruptible` (per-job cancel) | LOW | `cancel-in-progress` is workflow-level only |

---

## Components That Migrate With Limitations (Partial Support)

| GitLab Feature | Converts To | Limitation |
|---|---|---|
| `rules: if` (complex) | `if:` expression | No `&&` with variable expansion |
| `include: local` | Reusable workflows | Must become separate `.yml` file |
| `include: project` | Cross-repo reusable WF | Needs org-level visibility |
| `parallel: matrix` | `strategy.matrix` | Can't be dynamic from prior job |
| `services` (with entrypoint) | `services` | No custom entrypoint/command |
| `cache: policy: pull` | `actions/cache` | No pull-only mode |
| `trigger: strategy: depend` | (none) | No "wait for downstream" |
| Runner `tags` (custom) | `runs-on` labels | Must configure labels manually |
| `only/except` (legacy) | `on:` push/PR filters | Per-job path filter limited |
| `when: manual` | `workflow_dispatch` | Different UX, no inline button |

---

## Workarounds for Common Blocked Features

| Blocked Feature | Recommended Workaround |
|---|---|
| Dynamic child pipelines | Use dynamic matrix generation or reusable workflows |
| Multi-project triggers | Use `repository_dispatch` or `workflow_dispatch` events |
| Docker-in-Docker | Use `docker/build-push-action` or self-hosted runner with Docker |
| GitLab templates | Find equivalent GitHub Action or write composite action |
| Custom executors | Set up self-hosted runner with matching capabilities |
| `rules: exists` | Use `hashFiles() != ''` or shell `test -f` in a step |
| `rules: if` with regex | Use `contains()`, `startsWith()`, `endsWith()` functions |
| Cross-pipeline artifacts | Use `actions/download-artifact` with `run-id` or external storage |
| Review Apps | Custom deploy workflow + scheduled cleanup workflow |
| Manual approval gates | GitHub environment protection rules (required reviewers) |
| Conditional retry | Use `nick-fields/retry@v3` action |
| Package registry auth | Use `secrets.GITHUB_TOKEN` with `ghcr.io` |
| Delayed jobs | Use `sleep` in a step or scheduled `workflow_dispatch` |
| Coverage regex | Use a coverage action (e.g., `irongut/CodeCoverageSummary`) |
| Merge trains | Use GitHub merge queue (different config) |

---

## Components That Migrate Fully (No Issues)

| GitLab Feature | GitHub Actions Equivalent |
|---|---|
| `stages` | Jobs with `needs` |
| `jobs` + `script` | Jobs + `run` steps |
| `variables` | `env` (global + job-level) |
| `image` | `container: { image: }` |
| `services` (basic) | `services: { svc: { image: } }` |
| `artifacts: paths` | `actions/upload-artifact@v4` |
| `cache: paths` | `actions/cache@v4` |
| `needs` | `needs` |
| `parallel: matrix` (static) | `strategy: matrix` |
| `environment` | `environment` |
| `timeout` | `timeout-minutes` |
| `allow_failure` | `continue-on-error: true` |
| `resource_group` (basic) | `concurrency` group |
| `extends` / templates | Resolved inline (flattened) |
| `release` | `softprops/action-gh-release@v2` |
| `before_script` | Setup step |
| `after_script` | Cleanup step (`if: always()`) |
| `artifacts: reports: junit` | `dorny/test-reporter@v1` |
| `schedules` | `on: schedule: cron` |
| `tags` (standard: linux/windows/macos) | `runs-on: ubuntu/windows/macos-latest` |

---

## Summary

```
FULLY BLOCKED (no equivalent exists):
  - Dynamic child pipelines
  - Multi-project pipeline orchestration
  - GitLab CI templates (Auto-DevOps etc.)
  - Custom executors
  - Merge trains

NEEDS WORKAROUND (action/config required):
  - Docker-in-Docker         → self-hosted runner or docker actions
  - Conditional retry        → nick-fields/retry action
  - File existence rules     → hashFiles() or shell check
  - Manual approval          → environment protection rules
  - Cross-pipeline artifacts → external storage or API

ARCHITECTURE CHANGE (works but differently):
  - includes         → reusable workflows
  - Templates        → composite actions or starter workflows
  - Review apps      → custom deployment workflows
  - Package registry → ghcr.io with GITHUB_TOKEN
```
