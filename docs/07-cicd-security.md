# 07 — CI/CD & security (Snyk)

## Pipeline (`.github/workflows/ci.yml`)

```mermaid
flowchart LR
  L[lint<br/>ruff] --> D
  T[test matrix<br/>6 services] --> D
  E[agent offline evals] --> D
  F[frontend<br/>typecheck + build] --> D
  S[security<br/>Snyk OSS/Code/IaC] --> D
  D[docker build matrix<br/>+ snyk container] -->|main only| P[push GHCR :sha]
  P --> R[deploy.yml<br/>tag / manual → production approval]
```

| Stage | Gate |
|---|---|
| Lint | `ruff check services` must pass |
| Tests | every service's pytest green |
| Agent evals | offline evals 100% pass |
| Frontend | `npm ci`, `tsc --noEmit`, `vite build` |
| Snyk Open Source | each `services/*/requirements.txt` + `services/common`, `frontend/package.json`: fail on **high+** |
| Snyk Code (SAST) | fail on **high+** |
| Snyk IaC | `deploy/k8s`, `docker-compose.yml`: fail on **high+** |
| Snyk Container | each image: fail on **high+** with an available fix (`--fail-on=upgradable`) |
| SARIF | results uploaded to GitHub code scanning (visible in PR) |
| Push | only on `main`, images tagged with commit SHA |

Security jobs run only when the `SNYK_TOKEN` secret is configured (job-level `if` on an env var), so forks and first-time setups still get green tests.

## Secrets
- CI: GitHub Actions secrets (`SNYK_TOKEN`, `KUBE_CONFIG`), `GITHUB_TOKEN` for GHCR. Never echo them.
- Runtime: `JWT_SECRET`, `ANTHROPIC_API_KEY` via Kubernetes Secret synced from a secret manager (External Secrets Operator). `.env` only for local, git-ignored; `.env.example` documents keys.
- Claude Code is denied reading `.env`/keys and blocked from editing them (hooks).

## Supply chain
- Dependabot for pip, npm, docker, GitHub Actions (weekly).
- Pin actions to major versions (upgrade to SHA pinning for prod hardening).
- SBOM: `snyk sbom --format=cyclonedx1.4+json` per image as a release artifact.
- Images: slim base, non-root user, HEALTHCHECK, no build tools in runtime layer.

## Ignore policy
`.snyk` ignores require a reason + expiry ≤ 90 days, reviewed at every release (see `security-scan` skill).

## Deploy (`.github/workflows/deploy.yml`)
Triggered by tag `v*` or manually with a tag/SHA → `production` environment (required reviewers) → kustomize image set → `kubectl apply -k deploy/k8s` → rollout status → gateway `/health` smoke. Rollback: `kubectl rollout undo` or redeploy previous tag.
