# 07 — Sequence diagrams

All calls pass through CloudFront → WAF → ALB → Envoy gateway (omitted below unless relevant). "outbox→Kafka" means the event is written in the same DB transaction as the state change and published by the relay.

## 1. Buy a policy (quote → underwriting → payment → active)

```mermaid
sequenceDiagram
  autonumber
  actor C as Customer
  participant GW as api-gateway
  participant UW as underwriting
  participant POL as policy
  participant PAY as payment
  participant PSP as PSP (UPI/card)
  participant K as Kafka
  participant N as notification

  C->>GW: POST /api/quotes (Bearer Cognito token)
  GW->>GW: verify JWT, rate limit
  GW->>UW: forward
  UW->>POL: GET /api/products/{code} (cached)
  UW->>UW: rating + rules (factor/decline/refer)
  alt referred (e.g. BMI, sum insured > threshold)
    UW-->>C: quote status=referred
    UW->>K: QuoteReferred (outbox)
    Note over UW: underwriter decides via /api/underwriting/referrals/{id}/decision
  else eligible
    UW-->>C: quote (premium, breakdown)
  end
  C->>GW: POST /api/quotes/{id}/accept  Idempotency-Key
  GW->>UW: forward
  UW->>POL: POST /api/policies (M2M scope policy/create) → pending_payment
  UW->>PAY: POST /api/billing/invoices (M2M) → invoice
  UW-->>C: {quote, policy, invoice}
  C->>GW: POST /api/billing/invoices/{id}/checkout
  GW->>PAY: forward
  PAY->>PSP: create order
  PAY-->>C: {order_id, key_id}
  C->>PSP: pay in PSP hosted checkout (UPI intent / card / net-banking)
  PSP-->>PAY: webhook payment.captured (signed)
  PAY->>PAY: verify signature, record payment (last4/masked VPA only)
  PAY->>K: PaymentCaptured (outbox)
  K-->>POL: PaymentCaptured
  POL->>POL: pending_payment → active (idempotent on event_id), policy_versions v1
  POL->>K: PolicyActivated
  K-->>N: PolicyActivated → email + SMS + in-app with policy schedule link
```

## 2. Policy lifecycle: endorse, renew (auto-renew), cancel

```mermaid
sequenceDiagram
  autonumber
  participant CR as CronJob renewals (daily)
  participant POL as policy
  participant UW as underwriting
  participant PAY as payment
  participant PSP as PSP
  participant K as Kafka
  participant N as notification
  actor C as Customer
  actor IA as Insurance agent

  IA->>POL: POST /api/policies/{id}/endorsements {add member}  If-Match
  POL->>UW: POST /api/quotes (M2M, endorsement pricing)
  POL->>PAY: POST /api/billing/invoices (premium delta)
  POL->>K: PolicyEndorsed (version n+1)

  CR->>POL: scan policies end_date in 45 days
  POL->>UW: renewal pricing (claims history factor)
  POL->>K: RenewalDue
  K-->>N: renewal notice (T-45, T-15, T-3)
  alt auto_renew with active mandate
    K-->>PAY: RenewalDue
    PAY->>N: pre-debit notification (T-1, RBI rule) via notification.requests
    PAY->>PSP: debit mandate
    PSP-->>PAY: webhook captured
    PAY->>K: PaymentCaptured(kind=renewal)
    K-->>POL: create renewed term, old → renewed, new → active
  else manual
    C->>POL: POST /api/policies/{id}/renew → invoice → checkout as in §1
  end
  alt not paid by end_date + grace
    POL->>POL: active → lapsed
    POL->>K: PolicyLapsed
  end

  C->>POL: POST /api/policies/{id}/cancel {reason}
  POL->>POL: compute refund (free-look / short-period), active → cancelled
  POL->>K: PolicyCancelled + RefundRequested
  K-->>PAY: refund via PSP → RefundProcessed → notification
```

## 3. Claim processing (reimbursement, with documents, officer decision, payout)

```mermaid
sequenceDiagram
  autonumber
  actor C as Customer
  participant CLM as claims
  participant POL as policy
  participant DOC as document
  participant S3 as S3
  participant TX as Textract / Claude Haiku
  participant FR as fraud/risk service
  participant K as Kafka
  actor CO as Claims officer
  participant PAY as payment
  participant N as notification

  C->>CLM: POST /api/claims {policy_id, incident_date, type, amount}
  CLM->>POL: GET /api/policies/{id} (user token): own, active, in term, amount ≤ cover
  CLM->>FR: risk score (async-safe, timeout 2 s, fallback to rules)
  CLM->>CLM: fraud score + flags, status=documents_pending, required doc checklist
  CLM->>K: ClaimSubmitted
  K-->>N: acknowledgement with claim number + doc list
  CLM-->>C: claim + required_documents

  loop each required document
    C->>DOC: POST /api/documents/upload-url
    DOC-->>C: pre-signed POST (quarantine/)
    C->>S3: upload
    C->>DOC: POST /api/documents/{id}/complete
    S3-->>DOC: GuardDuty malware scan result (EventBridge)
    DOC->>S3: promote quarantine → clean
    DOC->>TX: OCR + field extraction (bill total, dates, patient, hospital)
    DOC->>K: DocumentProcessed {extractions, confidence}
    K-->>CLM: link doc, auto-check (amount vs bill, dates vs incident)
  end
  CLM->>CLM: all docs present → under_review, assign by line/region (ABAC)
  CLM->>K: ClaimReadyForReview
  CO->>CLM: GET /api/claims/{id} (+ docs, extractions, fraud flags, AI summary)
  CO->>CLM: POST /documents/{doc}/verify ×n
  CO->>CLM: POST /api/claims/{id}/decision approve 45,000  If-Match, Idempotency-Key
  CLM->>CLM: ABAC: amount ≤ authority_limit? else senior review_task
  CLM->>CLM: under_review → approved (cap = min(claimed, cover − deductible))
  CLM->>K: ClaimApproved
  K-->>PAY: create payout (unique per claim) → PSP payouts / NEFT
  PAY->>K: PayoutProcessed
  K-->>CLM: approved → paid
  K-->>N: decision + payout notifications (reasons, appeal path)
```

## 4. Cashless claim (hospital network pre-authorisation)

```mermaid
sequenceDiagram
  autonumber
  participant H as Hospital / TPA
  participant CLM as claims
  participant POL as policy
  actor CO as Claims officer
  participant K as Kafka

  H->>CLM: POST /api/claims/preauth (mTLS + HMAC) {member, policy no, diagnosis, estimate}
  CLM->>POL: verify member + cover (M2M scope policy/read)
  CLM->>CLM: create claim (type=cashless) + preauth=requested, SLA 1 h
  CLM->>K: PreauthRequested
  CO->>CLM: POST /api/claims/preauth/{id}/decision approve ₹1,20,000
  CLM-->>H: callback approved (within IRDAI 1-hour TAT)
  H->>CLM: final bill at discharge (callback)
  CLM->>CLM: final approval (≤ 3 h TAT) → ClaimApproved (beneficiary=hospital)
```

## 5. AI assistant: "Check my claim status" (with escalation path)

```mermaid
sequenceDiagram
  autonumber
  actor C as Customer
  participant AG as agent-service (harness)
  participant BR as Bedrock Claude Opus 5.5
  participant CLM as claims
  participant KS as knowledge
  participant OS as OpenSearch

  C->>AG: POST /api/agent/chat/stream "Where is my claim?"
  AG->>AG: input guardrails, budget, session lock
  AG->>BR: system + customer tools + history
  BR-->>AG: tool_use list_my_claims
  AG->>CLM: GET /api/claims (user token)
  AG->>BR: tool_result (wrapped, redacted)
  BR-->>AG: tool_use get_claim_requirements(CLM-001234)
  AG->>CLM: GET /api/claims/{id}/requirements
  BR-->>AG: tool_use search_knowledge("reimbursement documents discharge summary")
  AG->>KS: POST /api/knowledge/search (audience=customer)
  KS->>OS: hybrid query + filters
  KS-->>AG: chunks + confidence=high
  AG->>BR: search_result blocks (citations on)
  BR-->>AG: answer + citations
  AG->>AG: groundedness check (Haiku), audit run
  AG-->>C: "Your claim is waiting for the discharge summary … [Claims guide §3.2]" + upload link
  opt user: "This is taking too long, I want to complain"
    BR-->>AG: tool_use escalate_to_human(reason=user_request)
    AG->>CLM: POST review_tasks (source=ai_agent, transcript ref)
    AG-->>C: "I've raised this with a claims officer (ticket …, response within 24 h)"
  end
```
