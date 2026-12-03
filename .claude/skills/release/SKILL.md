---
name: release
description: Cut a release and deploy to production on Kubernetes — versioning, CI/security gates, tagging, deploy workflow, verification and rollback. Use when shipping or rolling back.
---

# Release

## 1. Version
SemVer for the whole platform: `vMAJOR.MINOR.PATCH`. MAJOR = breaking API contract (requires a contract change in `docs/02-architecture.md` and the frontend/agent update in the same release).

## 2. Gates (all green on `main`)
- [ ] `ci.yml`: lint, 6× service tests, agent offline evals, frontend build
- [ ] Snyk: no new high/critical (open source, code, container, IaC); expiring `.snyk` ignores reviewed
- [ ] Images built and pushed to GHCR tagged with the commit SHA
- [ ] If prompts/tools changed: `run_live.py` evals against the real model
- [ ] Changelog entry: features, contract changes, migrations, config/secret changes

## 3. Ship
```powershell
git tag -a v1.2.0 -m "v1.2.0"; git push origin v1.2.0
```
The tag triggers `.github/workflows/deploy.yml` → waits for `production` environment approval → `kustomize edit set image` to the SHA → `kubectl apply -k deploy/k8s` → `kubectl rollout status` per deployment → smoke `/health` through the gateway.

## 4. Verify (first 30 min)
- Error rate / p95 latency per service; agent: refusals, step-cap hits, tool errors (`GET /api/agent/runs`).
- Canary journey: login → quote → accept → pay (test card 4242…) → file claim.

## 5. Rollback
```bash
kubectl -n insurance rollout undo deployment/<svc>     # one service
# or: Actions → deploy → Run workflow with the previous tag
```
DB migrations must stay backward compatible for one release (expand → migrate → contract), so an app rollback never needs a DB rollback.
