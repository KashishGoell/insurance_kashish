# 02 — Data architecture: PostgreSQL schema, OpenSearch, Redis, Kafka, S3

**Database per service** (D6): every service has its own database and login role on RDS. Tables below are grouped by owning DB. Cross-service references are **IDs only, no foreign keys** across databases. Each DB also has `outbox` and `processed_events`, shown once in §1.0.

Conventions: `id uuid` PK (`gen_random_uuid()`), human numbers (`POL-…`), money `numeric(14,2)` in INR, timestamps `timestamptz`. PII columns that need field-level encryption use `bytea` with envelope encryption (KMS data key, `insurance_common.crypto`), plus a `*_hash` column (HMAC-SHA256) when we need lookups. Soft delete via `deleted_at` where GDPR/DPDP erasure must be a tombstone.

## 1. Relational schema (PostgreSQL 16)

```mermaid
erDiagram
  USERS ||--o{ USER_ROLES : has
  ROLES ||--o{ USER_ROLES : grants
  USERS ||--o{ CONSENTS : gives
  PRODUCTS ||--o{ POLICIES : "instantiated as"
  POLICIES ||--o{ POLICY_VERSIONS : "endorsed as"
  POLICIES ||--o{ POLICY_MEMBERS : covers
  POLICIES ||--o{ RENEWALS : renews
  QUOTES ||--o{ UW_REFERRALS : "may need"
  CLAIMS ||--o{ CLAIM_EVENTS : timeline
  CLAIMS ||--o{ CLAIM_DOCUMENTS : evidence
  CLAIMS ||--o| PREAUTHS : "cashless"
  INVOICES ||--o{ PAYMENTS : settled_by
  PAYMENTS ||--o{ REFUNDS : refunded_by
  MANDATES ||--o{ INVOICES : "auto-debits"
  DOCUMENTS ||--o{ DOCUMENT_EXTRACTIONS : yields
  NOTIFICATIONS }o--|| TEMPLATES : uses
```

### 1.0 Common to every service DB

```sql
CREATE TABLE outbox (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  topic         text        NOT NULL,          -- e.g. insureco.claim.events.v1
  aggregate_id  text        NOT NULL,          -- Kafka key → per-aggregate ordering
  event_type    text        NOT NULL,          -- ClaimApproved
  payload       jsonb       NOT NULL,          -- no PAN, minimal PII
  headers       jsonb       NOT NULL DEFAULT '{}',  -- trace id, actor, schema version
  created_at    timestamptz NOT NULL DEFAULT now(),
  published_at  timestamptz
);
CREATE INDEX outbox_unpublished ON outbox (created_at) WHERE published_at IS NULL;

CREATE TABLE processed_events (                -- consumer idempotency
  event_id     uuid PRIMARY KEY,
  consumer     text NOT NULL,
  processed_at timestamptz NOT NULL DEFAULT now()
);
```

### 1.1 identity DB (identity-service)

```sql
CREATE TABLE users (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cognito_sub    uuid UNIQUE NOT NULL,
  email          citext UNIQUE NOT NULL,
  phone_e164     text,
  full_name      text NOT NULL,
  dob_enc        bytea,                         -- field-level encrypted
  pan_last4      char(4),                       -- KYC: never full PAN in our DB
  pan_hash       bytea,                         -- HMAC for dedupe
  aadhaar_ref    text,                          -- KYC provider reference token only; never Aadhaar number (UIDAI rules)
  kyc_status     text NOT NULL DEFAULT 'pending' CHECK (kyc_status IN ('pending','verified','failed','expired')),
  kyc_verified_at timestamptz,
  status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active','locked','disabled','erased')),
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  deleted_at     timestamptz
);

CREATE TABLE roles (
  code        text PRIMARY KEY,                 -- customer, insurance_agent, claims_officer, underwriter, operations, admin
  description text NOT NULL
);

CREATE TABLE permissions (
  code        text PRIMARY KEY,                 -- claims:decide, policies:write, users:manage ...
  description text NOT NULL
);

CREATE TABLE role_permissions (
  role_code       text REFERENCES roles(code),
  permission_code text REFERENCES permissions(code),
  PRIMARY KEY (role_code, permission_code)
);

CREATE TABLE user_roles (
  user_id    uuid REFERENCES users(id),
  role_code  text REFERENCES roles(code),
  granted_by uuid NOT NULL,
  granted_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_code)
);

CREATE TABLE user_attributes (                  -- ABAC
  user_id          uuid PRIMARY KEY REFERENCES users(id),
  branch_code      text,
  region           text,
  product_lines    text[] NOT NULL DEFAULT '{}',   -- {health,motor}
  authority_limit  numeric(14,2),                  -- claims/UW approval ceiling, INR
  agency_code      text                            -- insurance_agent → their book
);

CREATE TABLE agent_customers (                  -- which customers an insurance_agent manages
  agent_user_id    uuid REFERENCES users(id),
  customer_user_id uuid REFERENCES users(id),
  assigned_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (agent_user_id, customer_user_id)
);

CREATE TABLE consents (                         -- GDPR / DPDP Act 2023
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid REFERENCES users(id),
  purpose     text NOT NULL,                    -- marketing, ai_assistant, data_sharing_tpa
  granted     boolean NOT NULL,
  version     text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now()
);
```

Cognito stays the system of record for credentials and MFA. `users` holds profile, KYC state and roles. Cognito groups mirror `user_roles` and are synced by identity-service.

### 1.2 policy DB (policy-service)

```sql
CREATE TABLE products (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code              text UNIQUE NOT NULL,             -- HEALTH-SILVER
  name              text NOT NULL,
  line              text NOT NULL CHECK (line IN ('motor','home','health','life')),
  irdai_uin         text,                             -- IRDAI Unique Identification Number
  version           int  NOT NULL DEFAULT 1,
  base_rate         numeric(12,4) NOT NULL,
  coverage_options  numeric(14,2)[] NOT NULL,
  deductible_options numeric(14,2)[] NOT NULL,
  benefits          jsonb NOT NULL DEFAULT '[]',       -- [{code,name,limit,sublimit,waiting_days}]
  exclusions        jsonb NOT NULL DEFAULT '[]',
  wording_doc_id    uuid,                             -- document-service id of the policy wording PDF
  active            boolean NOT NULL DEFAULT true,
  effective_from    date NOT NULL,
  effective_to      date
);

CREATE TABLE policies (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  policy_number    text UNIQUE NOT NULL,
  customer_id      uuid NOT NULL,
  agent_id         uuid,                              -- insurance_agent who sold it
  product_code     text NOT NULL REFERENCES products(code),
  product_version  int  NOT NULL,
  line             text NOT NULL,
  coverage_amount  numeric(14,2) NOT NULL,
  deductible       numeric(14,2) NOT NULL,
  premium          numeric(14,2) NOT NULL,
  gst_amount       numeric(14,2) NOT NULL DEFAULT 0,
  term_months      int  NOT NULL,
  start_date       date NOT NULL,
  end_date         date NOT NULL,
  status           text NOT NULL CHECK (status IN ('draft','pending_payment','active','lapsed','cancelled','expired','renewed')),
  auto_renew       boolean NOT NULL DEFAULT false,
  quote_id         uuid,
  risk_data        jsonb NOT NULL DEFAULT '{}',
  version          int  NOT NULL DEFAULT 1,           -- optimistic locking
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON policies (customer_id);
CREATE INDEX ON policies (status, end_date);          -- renewal scans

CREATE TABLE policy_versions (                        -- endorsements / immutable history
  policy_id   uuid REFERENCES policies(id),
  version     int  NOT NULL,
  change_type text NOT NULL,                          -- issue, endorse, renew, cancel
  snapshot    jsonb NOT NULL,
  changed_by  uuid NOT NULL,
  reason      text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (policy_id, version)
);

CREATE TABLE policy_members (                         -- insured persons (health/life) / vehicles (motor)
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  policy_id   uuid REFERENCES policies(id),
  member_type text NOT NULL,                          -- self, spouse, child, vehicle, property
  name        text,
  dob_enc     bytea,
  identifiers jsonb NOT NULL DEFAULT '{}'             -- reg no., chassis last4 ...
);

CREATE TABLE renewals (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  policy_id       uuid REFERENCES policies(id),
  new_policy_id   uuid,
  due_date        date NOT NULL,
  renewal_premium numeric(14,2),
  status          text NOT NULL CHECK (status IN ('scheduled','notified','quoted','paid','renewed','lapsed','declined')),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cancellations (
  policy_id     uuid PRIMARY KEY REFERENCES policies(id),
  requested_by  uuid NOT NULL,
  reason        text NOT NULL,
  effective_date date NOT NULL,
  refund_amount numeric(14,2) NOT NULL,              -- short-period / pro-rata per product rules
  created_at    timestamptz NOT NULL DEFAULT now()
);
```

### 1.3 underwriting DB (underwriting-service)

```sql
CREATE TABLE quotes (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  quote_number    text UNIQUE NOT NULL,
  customer_id     uuid NOT NULL,
  agent_id        uuid,
  product_code    text NOT NULL,
  coverage_amount numeric(14,2) NOT NULL,
  deductible      numeric(14,2) NOT NULL,
  term_months     int NOT NULL,
  risk_inputs     jsonb NOT NULL,
  premium         numeric(14,2),
  breakdown       jsonb NOT NULL DEFAULT '{}',        -- factor → multiplier
  risk_score      numeric(5,2),
  status          text NOT NULL CHECK (status IN ('open','referred','accepted','declined','expired')),
  decline_reasons text[] NOT NULL DEFAULT '{}',
  expires_at      timestamptz NOT NULL,
  policy_id       uuid,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE uw_rules (                             -- versioned, data-driven rating & referral rules
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  line        text NOT NULL,
  rule_code   text NOT NULL,
  version     int  NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('factor','decline','refer')),
  expression  jsonb NOT NULL,                       -- JSONLogic
  active      boolean NOT NULL DEFAULT true,
  UNIQUE (rule_code, version)
);

CREATE TABLE uw_referrals (                         -- human underwriting tasks
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  quote_id      uuid REFERENCES quotes(id),
  reasons       text[] NOT NULL,
  assigned_to   uuid,
  status        text NOT NULL CHECK (status IN ('open','in_review','approved','approved_with_loading','declined')),
  loading_pct   numeric(5,2),
  exclusions    jsonb NOT NULL DEFAULT '[]',
  notes         text,
  decided_by    uuid,
  decided_at    timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
```

### 1.4 claims DB (claims-service)

```sql
CREATE TABLE claims (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  claim_number     text UNIQUE NOT NULL,
  policy_id        uuid NOT NULL,
  policy_number    text NOT NULL,
  customer_id      uuid NOT NULL,
  line             text NOT NULL,
  claim_type       text NOT NULL,                   -- cashless, reimbursement, own_damage, theft, death ...
  incident_date    date NOT NULL,
  description      text NOT NULL,
  amount_claimed   numeric(14,2) NOT NULL,
  approved_amount  numeric(14,2),
  status           text NOT NULL CHECK (status IN ('submitted','documents_pending','under_review','approved','rejected','paid','withdrawn')),
  fraud_score      int  NOT NULL DEFAULT 0,
  fraud_flags      text[] NOT NULL DEFAULT '{}',
  assigned_to      uuid,                            -- claims_officer
  decision_reason_code text,
  decision_notes   text,
  decided_by       uuid,
  sla_due_at       timestamptz,                     -- IRDAI turnaround
  version          int NOT NULL DEFAULT 1,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON claims (customer_id);
CREATE INDEX ON claims (status, assigned_to);

CREATE TABLE claim_events (
  id         bigserial PRIMARY KEY,
  claim_id   uuid REFERENCES claims(id),
  from_status text,
  to_status  text NOT NULL,
  actor_id   uuid NOT NULL,
  actor_type text NOT NULL CHECK (actor_type IN ('customer','staff','system','ai_agent')),
  note       text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE claim_documents (
  claim_id     uuid REFERENCES claims(id),
  document_id  uuid NOT NULL,                       -- document-service id
  doc_type     text NOT NULL,                       -- discharge_summary, fir, invoice, rc_copy
  required     boolean NOT NULL,
  verification text NOT NULL DEFAULT 'pending' CHECK (verification IN ('pending','verified','rejected','needs_resubmission')),
  verified_by  uuid,
  PRIMARY KEY (claim_id, document_id)
);

CREATE TABLE preauths (                             -- cashless (hospital network / TPA)
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  claim_id        uuid REFERENCES claims(id),
  hospital_code   text NOT NULL,
  tpa_reference   text,
  estimated_amount numeric(14,2) NOT NULL,
  approved_amount numeric(14,2),
  status          text NOT NULL CHECK (status IN ('requested','approved','partially_approved','denied','enhanced','closed')),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE review_tasks (                         -- human-in-the-loop, incl. AI escalations
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  claim_id    uuid REFERENCES claims(id),
  kind        text NOT NULL,                        -- review, fraud_check, ai_escalation, doc_verification
  source      text NOT NULL,                        -- rule, ai_agent, customer
  payload     jsonb NOT NULL DEFAULT '{}',
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','claimed','done','cancelled')),
  assigned_to uuid,
  due_at      timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now()
);
```

### 1.5 payment DB (payment-service)

```sql
CREATE TABLE invoices (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  invoice_number text UNIQUE NOT NULL,
  policy_id    uuid NOT NULL,
  customer_id  uuid NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('new_business','renewal','endorsement')),
  amount       numeric(14,2) NOT NULL,
  gst_amount   numeric(14,2) NOT NULL,
  due_date     date NOT NULL,
  status       text NOT NULL CHECK (status IN ('open','paid','overdue','void')),
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE payments (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_number  text UNIQUE NOT NULL,
  invoice_id      uuid REFERENCES invoices(id),
  customer_id     uuid NOT NULL,
  method          text NOT NULL CHECK (method IN ('upi','card','netbanking','mandate')),
  psp             text NOT NULL,                    -- razorpay / payu / stripe
  psp_payment_id  text UNIQUE NOT NULL,
  card_last4      char(4),                          -- ONLY last4; never PAN/CVV
  card_network    text,
  upi_vpa_masked  text,                             -- ab***@okhdfc
  amount          numeric(14,2) NOT NULL,
  status          text NOT NULL CHECK (status IN ('created','authorized','captured','failed','refunded','partially_refunded')),
  failure_code    text,
  idempotency_key text UNIQUE NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mandates (                             -- auto-renewal: UPI AutoPay / card e-mandate (RBI)
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id     uuid NOT NULL,
  policy_id       uuid NOT NULL,
  psp_mandate_id  text UNIQUE NOT NULL,
  method          text NOT NULL,
  max_amount      numeric(14,2) NOT NULL,
  frequency       text NOT NULL,
  status          text NOT NULL CHECK (status IN ('pending','active','paused','revoked','expired')),
  next_debit_on   date
);

CREATE TABLE refunds (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_id    uuid REFERENCES payments(id),
  amount        numeric(14,2) NOT NULL,
  reason        text NOT NULL,                      -- cancellation, free_look, duplicate
  psp_refund_id text UNIQUE,
  status        text NOT NULL CHECK (status IN ('requested','processed','failed')),
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE payouts (                              -- claim settlements
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  payout_number  text UNIQUE NOT NULL,
  claim_id       uuid NOT NULL UNIQUE,              -- one payout per claim (idempotent)
  customer_id    uuid NOT NULL,
  beneficiary    text NOT NULL CHECK (beneficiary IN ('customer','hospital','garage')),
  amount         numeric(14,2) NOT NULL,
  bank_ref_masked text,
  status         text NOT NULL CHECK (status IN ('initiated','processed','failed')),
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE psp_webhooks (                         -- raw signed webhook log (signature verified before insert)
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  psp         text NOT NULL,
  event_id    text UNIQUE NOT NULL,
  event_type  text NOT NULL,
  payload     jsonb NOT NULL,                       -- PSP payloads already tokenised; scrubbed of any card fields
  received_at timestamptz NOT NULL DEFAULT now()
);
```

### 1.6 document DB (document-service)

```sql
CREATE TABLE documents (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id      uuid NOT NULL,                      -- customer the doc belongs to
  entity_type   text NOT NULL CHECK (entity_type IN ('policy','claim','kyc','product','knowledge')),
  entity_id     text NOT NULL,
  doc_type      text NOT NULL,
  s3_key        text NOT NULL,                      -- quarantine/… then clean/…
  sha256        char(64) NOT NULL,
  mime_type     text NOT NULL,
  size_bytes    bigint NOT NULL,
  scan_status   text NOT NULL DEFAULT 'pending' CHECK (scan_status IN ('pending','clean','infected','failed')),
  ocr_status    text NOT NULL DEFAULT 'pending' CHECK (ocr_status IN ('pending','done','failed','skipped')),
  uploaded_by   uuid NOT NULL,
  retention_until date,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON documents (entity_type, entity_id);

CREATE TABLE document_extractions (
  document_id  uuid REFERENCES documents(id),
  extractor    text NOT NULL,                       -- textract_forms, textract_queries, claude_extract
  fields       jsonb NOT NULL,                      -- {patient_name, admission_date, total_bill, ...}
  confidence   jsonb NOT NULL,                      -- per-field
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (document_id, extractor)
);
```

### 1.7 notification DB

```sql
CREATE TABLE templates (
  code     text NOT NULL, channel text NOT NULL CHECK (channel IN ('email','sms','whatsapp','in_app','push')),
  locale   text NOT NULL DEFAULT 'en-IN', version int NOT NULL,
  dlt_template_id text,                              -- TRAI DLT registration for SMS
  body     text NOT NULL,
  PRIMARY KEY (code, channel, locale, version)
);
CREATE TABLE notifications (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      uuid NOT NULL,
  template_code text NOT NULL, channel text NOT NULL,
  dedupe_key   text UNIQUE NOT NULL,                 -- event_id + channel
  status       text NOT NULL CHECK (status IN ('queued','sent','delivered','failed','read')),
  provider_ref text, error text,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE preferences (
  user_id uuid, channel text, category text, opted_in boolean NOT NULL,
  PRIMARY KEY (user_id, channel, category)
);
```

### 1.8 knowledge DB (knowledge-service) and agent DB (agent-service)

```sql
-- knowledge
CREATE TABLE kb_sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_type text NOT NULL CHECK (source_type IN ('policy_wording','claims_guideline','regulation','faq','uw_manual')),
  title text NOT NULL, s3_key text NOT NULL, sha256 char(64) NOT NULL,
  product_code text, product_version int, line text,
  effective_from date, effective_to date,
  audience text[] NOT NULL DEFAULT '{customer}',     -- ACL: who may retrieve it
  status text NOT NULL CHECK (status IN ('pending','ingesting','indexed','failed','retired')),
  indexed_version int NOT NULL DEFAULT 0
);
CREATE TABLE kb_chunks (                            -- registry; vectors live in OpenSearch
  chunk_id text PRIMARY KEY,                        -- {source_id}:{version}:{ordinal}
  source_id uuid REFERENCES kb_sources(id),
  ordinal int NOT NULL, section_path text, page_from int, page_to int,
  token_count int NOT NULL, content_sha256 char(64) NOT NULL
);
CREATE TABLE ingestion_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), source_id uuid REFERENCES kb_sources(id),
  status text NOT NULL, stats jsonb NOT NULL DEFAULT '{}', error text,
  started_at timestamptz, finished_at timestamptz
);

-- agent (extends existing models)
-- sessions, runs, tool_calls, pending_actions (existing) + :
CREATE TABLE retrieval_logs (
  run_id uuid NOT NULL, query text NOT NULL, chunk_ids text[] NOT NULL,
  scores real[] NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE escalations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), session_id uuid NOT NULL, run_id uuid NOT NULL,
  reason text NOT NULL CHECK (reason IN ('low_confidence','no_grounding','policy_exception','user_request','refusal')),
  target_service text NOT NULL, target_task_id uuid, status text NOT NULL DEFAULT 'open',
  created_at timestamptz NOT NULL DEFAULT now()
);
```

### 1.9 Audit (cross-cutting)

Audit events are **not** a table every service writes to directly. Each service emits `AuditEvent` to `insureco.audit.events.v1` through its outbox. Two sinks consume the topic:

1. Firehose → **S3 audit-archive** (Object Lock compliance mode, 7 y), queryable with Athena.
2. **audit DB** (owned by identity-service, read API `/api/identity/audit` for admin):

```sql
CREATE TABLE audits (
  event_id     uuid PRIMARY KEY,
  occurred_at  timestamptz NOT NULL,
  actor_id     uuid, actor_role text, actor_type text NOT NULL,   -- user, service, ai_agent
  on_behalf_of uuid,                                              -- AI agent acting for a user
  action       text NOT NULL,                                     -- claim.decide, policy.cancel
  resource     text NOT NULL,                                     -- claim:CLM-001234
  outcome      text NOT NULL CHECK (outcome IN ('success','denied','error')),
  ip_hash      bytea, user_agent text, trace_id text,
  details      jsonb NOT NULL DEFAULT '{}'
) PARTITION BY RANGE (occurred_at);                              -- monthly partitions, 13-month hot retention
```

## 2. OpenSearch vector index design

One alias per corpus, backed by versioned indices so a re-embed is a blue/green swap: `kb-chunks` → `kb-chunks-v3`. Claims documents get a separate index because their ACL is per customer.

```json
PUT kb-chunks-v3
{
  "settings": {
    "index": { "knn": true, "number_of_shards": 3, "number_of_replicas": 1, "refresh_interval": "5s" },
    "analysis": {
      "analyzer": {
        "insurance_en": {
          "type": "custom", "tokenizer": "standard",
          "filter": ["lowercase", "insurance_synonyms", "english_stemmer"]
        }
      },
      "filter": {
        "insurance_synonyms": { "type": "synonym_graph", "synonyms_path": "analyzers/F123456789" },
        "english_stemmer": { "type": "stemmer", "language": "light_english" }
      }
    }
  },
  "mappings": {
    "dynamic": "strict",
    "properties": {
      "chunk_id":        { "type": "keyword" },
      "source_id":       { "type": "keyword" },
      "source_type":     { "type": "keyword" },
      "title":           { "type": "text", "analyzer": "insurance_en", "fields": { "raw": { "type": "keyword" } } },
      "section_path":    { "type": "text", "analyzer": "insurance_en" },
      "content":         { "type": "text", "analyzer": "insurance_en" },
      "content_vector":  {
        "type": "knn_vector", "dimension": 1024,
        "method": { "name": "hnsw", "engine": "faiss", "space_type": "innerproduct",
                    "parameters": { "m": 32, "ef_construction": 256 } }
      },
      "policy_id":       { "type": "keyword" },
      "product_code":    { "type": "keyword" },
      "product_version": { "type": "integer" },
      "line":            { "type": "keyword" },
      "coverage_types":  { "type": "keyword" },
      "effective_from":  { "type": "date" },
      "effective_to":    { "type": "date" },
      "audience":        { "type": "keyword" },
      "language":        { "type": "keyword" },
      "page_from":       { "type": "integer" },
      "page_to":         { "type": "integer" },
      "s3_uri":          { "type": "keyword", "index": false },
      "embedding_model": { "type": "keyword" },
      "indexed_at":      { "type": "date" }
    }
  }
}
```

| Index | Content | Mandatory filters at query time |
|---|---|---|
| `kb-chunks` | policy wordings, product brochures, claims guidelines, FAQs, regulations, UW manual | `audience` ∈ caller's roles; `effective_from ≤ as_of < effective_to`; optional `product_code`/`line` |
| `claim-docs` | OCR text of claim evidence (for officer search + agent "what's missing") | `customer_id` = caller **or** caller is staff with ABAC match; same mapping plus `claim_id`, `customer_id`, `doc_type` |

**Hybrid search pipeline:** min-max normalisation, then arithmetic mean with weights BM25 0.3 / vector 0.7, tuned with the eval set.

```json
PUT _search/pipeline/kb-hybrid
{
  "phase_results_processors": [{
    "normalization-processor": {
      "normalization": { "technique": "min_max" },
      "combination": { "technique": "arithmetic_mean", "parameters": { "weights": [0.3, 0.7] } }
    }
  }]
}
```

Security: fine-grained access control with one backend role per service. `knowledge-service` gets write on `kb-*` and `agent-service` gets **read only through knowledge-service**, never direct. Document-level security on `claim-docs` enforces the customer filter as a second line of defence. Encryption at rest uses the `opensearch` KMS key, node-to-node TLS is on, and HTTPS is enforced.

## 3. Redis (ElastiCache Valkey) key design

| Key | Type | TTL | Owner |
|---|---|---|---|
| `rl:{route}:{sub}` | counter (Envoy global rate limit) | window | api-gateway |
| `sess:web:{sid}` | hash: refresh-token handle, device, mfa_at | 12 h sliding | identity (BFF session for web) |
| `jwks:cognito` | string | 1 h | gateway / services |
| `cache:product:{code}:{ver}` | JSON | 10 min | policy |
| `cache:policy-summary:{policy_id}` | JSON (no PII beyond IDs) | 60 s | policy |
| `agent:lock:{session_id}` | string (SET NX) | 120 s | agent (one run per session) |
| `agent:budget:{user_id}:{yyyymmdd}` | counter (tokens) | 26 h | agent (per-user cost cap) |
| `idem:{service}:{key}` | string (response hash) | 24 h | payment, underwriting (`Idempotency-Key`) |
| `rag:qcache:{sha256(query+filters)}` | JSON chunk ids | 15 min | knowledge |

PII and card data are never stored in Redis.

## 4. Kafka topics (MSK)

| Topic | Key | Partitions | Retention | Producers → main consumers |
|---|---|---|---|---|
| `insureco.policy.events.v1` | policy_id | 12 | 7 d | policy → notification, knowledge (customer policy index), payment (renewal invoices), audit |
| `insureco.underwriting.events.v1` | quote_id | 6 | 7 d | underwriting → notification, audit |
| `insureco.claim.events.v1` | claim_id | 12 | 7 d | claims → payment (`ClaimApproved` → payout), notification, document (request docs), audit |
| `insureco.payment.events.v1` | invoice_id | 12 | 7 d | payment → policy (`PaymentCaptured` → activate), notification, audit |
| `insureco.document.events.v1` | document_id | 6 | 7 d | document → claims (`DocumentVerified`), knowledge (`KnowledgeDocUploaded`) |
| `insureco.notification.requests.v1` | user_id | 6 | 3 d | any → notification |
| `insureco.agent.events.v1` | session_id | 6 | 7 d | agent → audit, claims (`EscalationRequested`) |
| `insureco.audit.events.v1` | resource | 12 | 30 d (+ S3 forever) | all → Firehose → S3, audit DB |
| `*.dlq` | same | 3 | 14 d | consumer failures after retries |

Event envelope (CloudEvents 1.0 style, JSON Schema in Glue Schema Registry, backward-compatible evolution only):

```json
{ "id": "uuid", "type": "insureco.claim.ClaimApproved", "source": "claims-service",
  "time": "2026-12-02T10:00:00Z", "subject": "CLM-001234", "dataschema": "claim.ClaimApproved/3",
  "traceparent": "00-…", "actor": { "id": "uuid", "type": "staff" },
  "data": { "claim_id": "…", "policy_id": "…", "approved_amount": "45000.00", "beneficiary": "hospital" } }
```

## 5. S3 layout

| Bucket | Prefixes | Notes |
|---|---|---|
| `insureco-<env>-documents` | `quarantine/{yyyy}/{mm}/{doc_id}`, `clean/{entity_type}/{entity_id}/{doc_id}` | Pre-signed PUT to `quarantine/` only (5 min, content-type + size bound). GuardDuty Malware Protection for S3 scans, then the doc is promoted to `clean/`. Macie scans for PII. |
| `insureco-<env>-knowledge-base` | `raw/{source_type}/…`, `parsed/{source_id}/{version}.jsonl` | Versioned; ingestion reads `raw/` and writes `parsed/` |
| `insureco-<env>-audit-archive` | `audit/dt=YYYY-MM-DD/` (Parquet via Firehose) | Object Lock compliance mode, 7 y |
| `insureco-<env>-logs` | ALB / CloudFront / WAF logs | lifecycle 400 d, then Glacier |
