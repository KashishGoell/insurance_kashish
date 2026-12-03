---
name: security-scan
description: Run Snyk security scans locally (open source deps, code/SAST, containers, IaC), triage findings, and manage the .snyk ignore policy. Use before a release, when CI's security job fails, or when adding dependencies.
---

# Security scan (Snyk)

Prereq: `npm i -g snyk` then `snyk auth` (or set `SNYK_TOKEN`). Never paste the token into files.

## Run
```powershell
# Open source (SCA) — install deps into the venv first so Snyk can resolve them
.\.venv\Scripts\python -m pip install -e services/common
foreach ($s in "auth","policy","quote","claims","payment","agent") {
  snyk test --file=services/${s}_service/requirements.txt --package-manager=pip --command=.venv\Scripts\python --skip-unresolved --severity-threshold=high
}
snyk test --file=frontend/package.json --severity-threshold=high

# Code (SAST)
snyk code test --severity-threshold=high

# Containers
docker compose build
snyk container test insurance-agent-service:latest --file=services/agent_service/Dockerfile --severity-threshold=high

# IaC
snyk iac test deploy/k8s docker-compose.yml --severity-threshold=medium
```

## Triage order
1. **Critical/High with fix available** → upgrade (change the manifest, never hand-edit a lockfile).
2. **No fix** → check reachability (is the vulnerable function used?). If not reachable, ignore with expiry.
3. **SAST** → fix in code. Watch for: hard-coded secrets (only dev defaults allowed, always env-overridable), SQL built from strings, SSRF via `ServiceClient` URLs, PII in logs.
4. **IaC** → fix manifests (securityContext, resources, NetworkPolicy).

## Ignore policy (`.snyk`)
Only with justification **and** an expiry ≤ 90 days:
```yaml
ignore:
  SNYK-PYTHON-EXAMPLE-123456:
    - '*':
        reason: Not reachable — we never call vulnerable parse_x(); tracked in SEC-42
        expires: 2027-03-01T00:00:00.000Z
```
Prefer `snyk ignore --id=<ID> --reason="..." --expiry=YYYY-MM-DD`. Review expiring ignores every release.

## Also check (manual)
- No full PAN / CVC in logs, DB, LLM context (grep `card_number`).
- `JWT_SECRET` not the dev default in prod. Agent tools that write are `requires_confirmation`.

Delegate a deeper review to the `security-reviewer` subagent.
