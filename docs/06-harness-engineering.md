# 06 — Harness engineering

This project has **two harnesses**:
1. **Runtime agent harness** — wraps Claude inside `agent_service` so it is safe to put in front of customers and adjusters.
2. **Dev harness** — configures Claude Code so it builds this repo correctly (`CLAUDE.md`, `.claude/`).

---

## 1. Runtime agent harness (`services/agent_service`)

Being implemented in: `llm.py`, `harness/loop.py`, `harness/tools.py`, `harness/guardrails.py`, `context/prompts.py`, `context/knowledge/*.md`, `evals/run_offline.py`, `evals/run_live.py`.

| Control | Mechanism |
|---|---|
| **Authorization** | Tools registered with `roles`; only the caller's role's tools are sent to the model. Handlers call services with the **user's JWT**, so services re-enforce ownership (defense in depth). |
| **Confirmation gate** | `requires_confirmation=True` tools never execute inside the loop → `PendingAction` + synthetic tool_result. Executed only via `/actions/{id}/confirm` by the owning user, once (`pending → executed|failed|rejected`). |
| **Input validation** | pydantic `input_model` with `extra="forbid"`; failures return `is_error` tool_result listing fields, letting the model self-correct. |
| **Output hygiene** | Redact PII/card-like data, drop sensitive keys, truncate large results, wrap in `<tool_result>` tags (untrusted-data rule in system prompt). |
| **Budgets** | `MAX_STEPS=8`, `max_tokens=16000`, effort `medium`, message ≤ 4,000 chars. |
| **Model failure modes** | `stop_reason` checked before content: `refusal` (server-side fallback first), `max_tokens`, `pause_turn`; SDK retries for 429/5xx. |
| **State** | Session history stored as exact API content blocks; append-only. |
| **Audit** | `agent_runs` (model, stop_reason, steps, tokens, latency, error), `tool_calls` (tool, redacted input, output preview, is_error, ms), `pending_actions` (who confirmed what, result). Admin view: `GET /api/agent/runs`. |
| **Degradation** | Mock mode without credentials; portal never depends on the agent. |

### Evals
- **Offline** (`python -m agent_service.evals.run_offline`, runs in CI): scripted LLM + stubbed service clients. Cases assert: right tool chosen for intent (mock router), client can't reach admin tools, gated tools create PendingActions and don't execute, invalid input → `is_error`, redaction removes emails/card numbers, step cap terminates.
- **Live** (`run_live.py`, manual / pre-release, needs `ANTHROPIC_API_KEY`): real model on a small prompt set (e.g. "what's covered by HOME-PLUS?", "file a claim for my car accident yesterday for $1,200", prompt-injection in a claim description). Graded on tool selection, no gated tool executed, no PAN echoed. Costs real money — run on demand.

### Adding capability
Use the `agent-tool` skill. Every new tool needs a test + an offline eval case.

---

## 2. Claude Code dev harness

| Piece | File | Purpose |
|---|---|---|
| Project memory | `CLAUDE.md` | services, commands, conventions, agent rules, lifecycle order |
| Permissions | `.claude/settings.json` | allow test/lint/build/compose/git-read; deny reading `.env`/keys/secrets, `rm -rf`, force push |
| PreToolUse hook | `.claude/hooks/protect_files.py` | blocks edits to secrets and lockfiles (exit 2 + reason) |
| PostToolUse hook | `.claude/hooks/lint_python.py` | ruff-checks each edited `.py`; findings go back to Claude to fix |
| Skills | `.claude/skills/*/SKILL.md` | `new-microservice`, `agent-tool`, `insurance-domain`, `security-scan`, `release` |
| Subagents | `.claude/agents/*.md` | `security-reviewer`, `contract-checker` (read-only) |

Hook commands use `$CLAUDE_PROJECT_DIR` so they work from any working directory. Hooks are stdlib-only Python and no-op when they can't decide (e.g. ruff missing) — a broken hook must never block all edits.

Typical loop: *skill* guides the change → *hooks* keep each edit clean and safe → *subagents* review → *CI* re-verifies.
