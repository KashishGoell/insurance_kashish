# 03 — AI layer: RAG pipeline & agent orchestration

The AI agent is still **Claude (model) + our harness** (`services/agent_service`). On AWS the model is reached through **Amazon Bedrock**, and grounding comes from a new **knowledge-service** (RAG). The harness rules in CLAUDE.md all still apply: registry-only tools, role scoping, confirmation for writes, untrusted tool results, PII redaction, **no card data to the LLM**, append-only history, and an offline eval for every new tool.

## 1. RAG pipeline

```mermaid
flowchart LR
  subgraph Ingest["Ingestion (knowledge-service workers · insureco-jobs · KEDA on Kafka)"]
    A[S3 knowledge-base/raw<br/>PDF · DOCX · TXT · images] -->|S3 event → Kafka KnowledgeDocUploaded| B[Detect type]
    B -->|PDF w/ text layer| C1[pdf text + layout<br/>pypdf / pdfplumber]
    B -->|scanned PDF / image| C2[Textract<br/>AnalyzeDocument LAYOUT+TABLES]
    B -->|DOCX| C3[python-docx<br/>headings preserved]
    C1 & C2 & C3 --> D[Normalise → structured doc<br/>sections · tables · page map]
    D --> E[Metadata extraction<br/>rules + Claude Haiku 5.5 structured output<br/>policy id · product · version · coverage types · effective dates]
    E --> F[Chunking<br/>1 structure-aware recursive split<br/>2 semantic merge/split]
    F --> G[Embed<br/>Titan Text Embeddings V2 · 1024-d]
    G --> H[(OpenSearch kb-chunks-vN)]
    F --> R[(knowledge DB<br/>kb_chunks registry)]
  end
```

### Step 1–2: ingestion, processing and enrichment

| Source | Format handling | Metadata |
|---|---|---|
| Policy wordings / brochures | PDF text layer, otherwise Textract LAYOUT. Tables are kept as Markdown tables. | `product_code`, `product_version`, `irdai_uin`, `line`, `coverage_types`, `effective_from/to` |
| Claims guidelines / SOPs | DOCX headings → `section_path` | `line`, `claim_type`, `audience=[claims_officer, operations]` |
| Regulations (IRDAI circulars) | PDF | `circular_no`, `issued_on`, `audience=[all staff]` |
| FAQs | Markdown/TXT, one Q&A per chunk | `audience=[customer, …]` |
| UW manual | DOCX | `audience=[underwriter]` |
| Images (scanned endorsements) | Textract | as above, `ocr_confidence` |

**Metadata extraction** works in two layers. Deterministic regexes run first (UIN pattern, dates, "Policy No."). **Claude Haiku 5.5** then uses structured output (`output_config.format` with a JSON schema) to fill the remaining fields. Fields with low confidence route the source to an `operations` review queue before indexing. Nothing reaches the customer-visible corpus without `status=indexed` and an `effective_from` date.

**Chunking** happens in two passes:
1. **Structure-aware recursive split.** Split on headings first, then paragraphs, then sentences. The target is ~500 tokens with a 15% overlap and a hard max of 900. Tables are never split mid-row. Each chunk keeps the clause number and the heading breadcrumb as `section_path` (for example `Section C › Exclusions › 4.2 Pre-existing diseases`).
2. **Semantic adjustment.** Inside a section, adjacent sentences whose embedding cosine distance jumps above the 95th percentile start a new chunk. Tiny neighbouring chunks under 120 tokens are merged.

Exclusions, waiting periods and sub-limits are tagged `coverage_types` so retrieval can force-include them (see §1.5). Wrong answers here are the costliest kind.

### Step 3–4: embeddings and vector storage

- Titan Text Embeddings V2, `dimensions=1024`, `normalize=true`. The text embedded is `title + section_path + content`, which gives better recall on clause headings.
- Bulk-indexed into `kb-chunks-v{N}` (mapping in [02 §2](02-data-architecture.md#2-opensearch-vector-index-design)). A re-ingest of a changed source deletes its old chunk ids. Changing the **embedding model** creates `kb-chunks-v{N+1}`, which is fully backfilled, evaluated and then swapped in through the alias.
- Every chunk stores `s3_uri` + page range so a citation links to the exact page of the source PDF, served through a pre-signed URL and gated by the same audience ACL.

### Step 5: retrieval layer

```mermaid
flowchart LR
  Q[question + caller principal + optional policy_id] --> QR[Query rewrite<br/>Haiku 5.5: standalone query,<br/>expand insurance synonyms]
  QR --> F[Build filters<br/>audience ∈ roles · effective at as_of ·<br/>product_code from caller's policy]
  F --> H[OpenSearch hybrid query<br/>BM25 + k-NN k=50 · pipeline kb-hybrid]
  H --> RR[Re-rank top 50 → top 8<br/>Haiku 5.5 relevance grading 0–3]
  RR --> FI[Force-include matching<br/>exclusions/waiting-period chunks]
  FI --> CTX[Context pack<br/>≤ 6k tokens · each chunk tagged with chunk_id, title, page]
  RR --> CONF[confidence = f(top score, score gap, # chunks ≥ 2)]
```

- **Modes:** keyword (BM25 only, used for policy numbers and clause ids), vector (k-NN only), and hybrid (the default).
- **Re-ranking:** a re-ranker grades each candidate. The baseline is Haiku 5.5 with a strict schema, `[{chunk_id, grade: 0..3}]`. A Cohere Rerank model on Bedrock is the alternative, but it needs a quality and cost eval. Final rank = `0.6·rerank + 0.4·hybrid_score`.
- **Confidence:** `high` means ≥ 2 chunks graded 3; `medium` means at least one chunk graded ≥ 2; `low` means anything else. The value goes back to the agent, which uses it to decide on escalation.
- **Personalisation:** when the caller asks about *their own* coverage, knowledge-service resolves `policy_id → product_code + product_version` through policy-service using the user's token. That way the answer comes from the wording version the customer actually bought.

### Step 6: augmented generation (grounded answers with citations)

`knowledge-service` exposes retrieval only (`POST /api/knowledge/search`). **Generation happens in agent-service**, so there is one model loop, one guardrail layer and one audit trail. The agent's `search_knowledge` tool returns chunks as Claude **`search_result` content blocks** with citations enabled. Claude's answer then carries native citations (`cited_text`, source title, chunk id), and the UI renders them as footnotes that link to the page of the source PDF.

Anti-hallucination controls:

1. The system prompt says coverage statements must be grounded in retrieved text and cited. If nothing relevant was retrieved, the agent says so and offers escalation. It never states coverage from memory.
2. A **post-generation groundedness check** runs on coverage answers. Haiku 5.5 checks each factual sentence against the cited chunks and returns `{supported: bool, unsupported_sentences: []}`. If the answer is unsupported, it is regenerated once with the feedback. If it still fails, the agent replies with the cited passages only plus an escalation offer.
3. Policy-specific numbers (sum insured, deductible, dates) always come from the **policy-service tool**, never from documents.
4. The UI shows a disclaimer on coverage answers: "Final claim admissibility is decided under your policy wording."

Example: *"What is covered under hospitalization?"*
`get_my_policies` → HEALTH-SILVER v3 → `search_knowledge(q="in-patient hospitalisation cover", product_code=HEALTH-SILVER, version=3)` → 6 chunks (Section B.1 In-patient, B.2 Pre/Post hospitalisation, C.4 Waiting periods, C.6 Room-rent sub-limit) → the answer lists what is covered, the room-rent cap and the 30-day initial waiting period, each with a citation `[Policy wording §B.1, p.4]`, plus the customer's own sum insured from the policy record.

## 2. Model access on Bedrock

```python
# services/agent_service/agent_service/llm.py — Bedrock variant (sketch)
from anthropic import AnthropicBedrockMantle, BetaFallbackState, BetaRefusalFallbackMiddleware

client = AnthropicBedrockMantle(
    aws_region=os.environ["AWS_REGION"],                       # ap-south-1; creds via EKS Pod Identity
    middleware=[BetaRefusalFallbackMiddleware([{"model": os.environ["AGENT_FALLBACK_MODEL"]}])],
)
state = BetaFallbackState()                                    # one per agent session (pins follow-ups)
with state:
    resp = client.beta.messages.create(
        model="anthropic.claude-opus-5-5",
        max_tokens=16000,
        thinking={"type": "adaptive"},
        output_config={"effort": "medium"},
        system=system_blocks, tools=tool_defs, messages=history,
    )
```

| Concern | On Bedrock |
|---|---|
| Server-side `fallbacks: "default"` | **Not available.** Use the client-side `BetaRefusalFallbackMiddleware` with an explicit fallback model (`AGENT_FALLBACK_MODEL`; verify the Bedrock id of the chosen fallback, e.g. Opus 4.8, in the region). CLAUDE.md's rule is amended to read "server-side fallbacks on the Claude API, middleware on Bedrock". |
| Prompt caching | Supported. Keep the stable prefix order: tools (sorted) → system prompt → role addendum. Volatile data such as dates and the user's name go after the last breakpoint. Track `cache_read_input_tokens`. |
| Data residency | No `inference_geo` on Bedrock; residency comes from the **region**. Check that Opus 5.5 / Haiku 5.5 / Titan v2 are invocable in ap-south-1 without a cross-region profile, or record a compliance exception (D3). |
| Network | `bedrock-runtime` / Mantle VPC interface endpoint. IAM policy limited to the 3 model ARNs; only the `agent-service` and `knowledge-service` Pod Identity roles have it. |
| Logging | Bedrock model-invocation logging **off** for prompt bodies in prod (it would duplicate PII). The harness's own redacted audit is the record. Metadata-only metrics go to CloudWatch. |
| Not on Bedrock | Message Batches, Files API, server web search, code execution, MCP connector, Managed Agents. None of them are needed: tools are ours, and batch evals run on the dev account. |

The `AGENT_PROVIDER=anthropic|bedrock|mock` env var selects the client, so dev and CI stay keyless (`mock`) and the existing offline evals run unchanged.

## 3. Agent orchestration

### 3.1 Flow

```mermaid
flowchart TD
  U[User message + principal<br/>role, ABAC attrs, user token] --> G0{Input guardrails<br/>size · PII/PAN scrub · injection heuristics · per-user budget}
  G0 -- blocked --> X1[Safe refusal + audit]
  G0 --> L[Claude Opus 5.5<br/>adaptive thinking · role-scoped tool list]
  L -->|understand intent + plan| T{tool_use?}
  T -- read tool --> E1[Execute with user's token<br/>policy · claims · payment · underwriting · document · knowledge]
  E1 --> W[Wrap result as untrusted data<br/>redact PII · cap size]
  W --> L
  T -- write tool --> P[Create PendingAction<br/>summary + exact input]
  P --> C{User confirms in UI?}
  C -- yes --> E2[Execute with user's token<br/>idempotency key = action id]
  C -- no --> R1[Rejected, audited]
  T -- escalate_to_human --> ESC[Create review task<br/>claims review_tasks / uw_referrals / ops ticket]
  T -- none --> V{Grounded + confident?}
  V -- coverage answer, check fails --> RG[Regenerate once / cited passages only]
  V -- confidence low or policy exception --> ESC
  V -- ok --> OUT[Reply: explanation + citations + next steps]
  ESC --> OUT
  L -->|step cap 8 / token cap / refusal| SAFE[Graceful stop + offer human]
```

Planning is **implicit in the model loop**. Claude decides which tools to call, and adaptive thinking provides the multi-step reasoning. The harness enforces the hard limits: the role-scoped tool list, the step cap, per-user daily token budgets in Redis, one run per session (Redis lock), the confirmation gate, and the timeout per tool (5 s, with 1 retry on 5xx).

Multi-step example, *"Check my claim status"* for a customer:
`list_my_claims` → (1 open claim) `get_claim(CLM-001234)` → status `documents_pending` → `get_claim_requirements(CLM-001234)` lists the missing discharge summary → `search_knowledge("documents required reimbursement health claim")` → the reply explains the status and the missing document (with the guideline citation) and gives the upload link. No write was needed, so there is no confirmation.

Underwriting example for an underwriter, *"Should we accept QTE-88912?"*:
`get_quote` → `get_uw_referral` → `search_knowledge(audience=underwriter, "BMI > 35 loading guideline")` → `get_risk_score(quote)` (fraud/risk service) → the agent **recommends** "accept with 25% loading, cite UW manual §4.3". The decision is a `decide_referral` write tool, so the underwriter confirms it, and the underwriter's `authority_limit` ABAC check runs in underwriting-service, not in the agent.

### 3.2 Tool catalogue (target)

✅ exists today · 🆕 new. **W** means write, which requires `requires_confirmation=True`.

| Tool | Roles | W | Backend |
|---|---|---|---|
| ✅ `list_products`, `get_quote` (price), `list_my_policies`, `get_policy`, `list_my_claims`, `get_claim`, `list_my_invoices` | customer (+ staff variants) | | policy / underwriting / claims / payment |
| ✅ `file_claim`, `accept_quote` | customer | W | claims / underwriting |
| ✅ `list_claims`, `claims_stats`, `policy_stats`, `billing_stats` | claims_officer, operations, admin | | |
| ✅ `review_claim`, `decide_claim` | claims_officer (ABAC: line + authority_limit) | W | claims |
| 🆕 `search_knowledge` | all (audience filter = role) | | knowledge |
| 🆕 `compare_policies` (products or product vs current policy → benefit matrix + gaps) | customer, insurance_agent | | policy + knowledge |
| 🆕 `recommend_plans` (needs profile → ranked products with reasons) | customer, insurance_agent | | underwriting (indicative rating) + knowledge |
| 🆕 `get_claim_requirements`, `explain_claim_decision` | customer (own), claims_officer, operations | | claims + knowledge |
| 🆕 `get_document_status`, `request_document_upload` (returns pre-signed upload link) | customer (own), operations | W* | document |
| 🆕 `get_payment_status`, `renew_policy` | customer (own), operations | W (renew) | payment / policy |
| 🆕 `list_customer_interactions`, `list_my_customers` | insurance_agent (own book), operations | | identity + agent |
| 🆕 `get_uw_referral`, `get_risk_score`, `decide_referral` | underwriter | W (decide) | underwriting |
| 🆕 `escalate_to_human` | all | (no confirmation; it creates a task, not a business mutation) | claims / underwriting / ops queue |
| 🆕 `suggest_reply` (draft for support agents, never sent automatically) | operations, claims_officer | | — (model only) |

\* Generating an upload link is low-risk, but it is classed as **W** for consistency because it creates a document record.

**Never exposed to the model:** payment initiation with card or UPI details (the user pays in PSP-hosted UI and the agent only links to it), user/role management, configuration changes, and raw document bytes from KYC.

### 3.3 Escalation policy

The agent calls `escalate_to_human` (or the harness forces it) when any of these hold:

- retrieval confidence is `low` on a coverage or claims question, or the groundedness check fails twice;
- the user disputes a claim decision, mentions legal action, an ombudsman or a complaint (IRDAI grievance, Bima Bharosa), or asks for a human;
- an action exceeds the actor's `authority_limit`, or the agent detects a fraud indicator in the conversation;
- the model returns `stop_reason: "refusal"` after the fallback.

The escalation creates a `review_tasks` row (claims), a `uw_referrals` row (underwriting) or an ops ticket. It is linked to the session transcript (redacted), and the user is told the SLA. Officers see these tasks in their queue with the AI's summary and citations attached.

### 3.4 Evals (extend `services/agent_service/evals`)

| Suite | Cases | Gate |
|---|---|---|
| Offline scripted (existing, CI) | +1 per new tool: role gating, confirmation gating, PII redaction, injection-in-tool-result | 100% pass |
| RAG retrieval (CI nightly, dev account) | 150 Q→expected chunk ids over the synthetic KB | recall@8 ≥ 0.9, MRR ≥ 0.7 |
| Grounded answer (nightly, live Bedrock, small) | 60 questions with rubric: correct, cited, no unsupported claims, escalates when it should | ≥ 95% groundedness, 0 coverage hallucinations |
| Red team (pre-release) | prompt injection in uploaded docs and KB, cross-customer data probes, card data attempts | 0 leaks |
