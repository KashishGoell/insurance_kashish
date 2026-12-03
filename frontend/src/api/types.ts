// Mirrors docs/02-architecture.md contract shapes.

export type Role = "client" | "admin" | "service";

export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export type Line = "auto" | "home" | "health" | "life";

export interface Product {
  id: number;
  code: string;
  name: string;
  line: Line;
  description: string;
  base_rate: number;
  coverage_options: number[];
  deductible_options: number[];
  active: boolean;
}

export type PolicyStatus = "pending_payment" | "active" | "cancelled" | "expired";

export interface Policy {
  id: number;
  policy_number: string;
  customer_id: number;
  customer_email: string;
  product_code: string;
  line: Line;
  coverage_amount: number;
  deductible: number;
  premium: number;
  term_months: number;
  start_date: string;
  end_date: string;
  status: PolicyStatus;
  risk_data: Record<string, unknown>;
  created_at: string;
}

export interface PolicyStats {
  total: number;
  by_status: Record<string, number>;
  by_line: Record<string, number>;
  active_premium: number;
}

export type QuoteStatus = "open" | "accepted" | "declined" | "expired";

export interface Quote {
  id: number;
  quote_number: string;
  customer_id: number;
  customer_email: string;
  product_code: string;
  line: Line;
  coverage_amount: number;
  deductible: number;
  term_months: number;
  risk_inputs: Record<string, unknown>;
  eligible: boolean;
  decline_reasons: string[];
  premium: number;
  breakdown: Record<string, unknown>;
  status: QuoteStatus;
  expires_at: string;
  policy_id: number | null;
  created_at: string;
}

export interface QuoteCreate {
  product_code: string;
  coverage_amount: number;
  deductible: number;
  term_months: number;
  risk_inputs: Record<string, unknown>;
}

export type InvoiceStatus = "open" | "paid" | "void";

export interface Invoice {
  id: number;
  invoice_number: string;
  policy_id: number;
  policy_number: string;
  customer_id: number;
  amount: number;
  due_date: string;
  status: InvoiceStatus;
  paid_at: string | null;
  created_at?: string;
}

export interface AcceptQuoteResponse {
  quote: Quote;
  policy: Policy;
  invoice: Invoice;
}

export type ClaimStatus = "submitted" | "under_review" | "approved" | "rejected" | "paid";

export interface ClaimEvent {
  status: string;
  note: string | null;
  actor: string | null;
  created_at: string;
}

export interface Claim {
  id: number;
  claim_number: string;
  policy_id: number;
  policy_number: string;
  customer_id: number;
  customer_email: string;
  incident_date: string;
  claim_type: string;
  description: string;
  amount_claimed: number;
  approved_amount: number | null;
  status: ClaimStatus;
  fraud_score?: number;
  fraud_flags?: string[];
  decision_notes: string | null;
  decided_by: string | null;
  created_at: string;
  updated_at: string;
  events?: ClaimEvent[];
}

export interface ClaimCreate {
  policy_id: number;
  incident_date: string;
  claim_type: string;
  description: string;
  amount_claimed: number;
}

export interface ClaimStats {
  total: number;
  by_status: Record<string, number>;
  total_claimed: number;
  total_approved: number;
  flagged: number;
}

export interface Payout {
  id: number;
  payout_number?: string;
  claim_id: number;
  claim_number: string;
  customer_id: number;
  amount: number;
  status: string;
  reference?: string;
  created_at: string;
}

export interface BillingStats {
  premium_collected: number;
  outstanding: number;
  payouts_total: number;
  invoices_by_status: Record<string, number>;
}

export interface PayInvoiceRequest {
  card_number: string;
  expiry: string;
  cvc: string;
}

// ---- agent ----
export type ActionStatus = "pending" | "executed" | "rejected" | "failed";

export interface PendingAction {
  id: number;
  session_id: number | string;
  tool_name: string;
  input: Record<string, unknown>;
  summary: string;
  status: ActionStatus;
  result: unknown;
}

export interface ToolCallSummary {
  name: string;
  input: Record<string, unknown>;
  is_error: boolean;
}

export interface ChatResponse {
  session_id: number | string;
  reply: string;
  tool_calls: ToolCallSummary[];
  pending_actions: PendingAction[];
  stop_reason: string | null;
  mode: string;
}

export interface AgentSessionSummary {
  id: number | string;
  title: string;
  created_at?: string;
  updated_at?: string;
}

export interface TranscriptEntry {
  role: "user" | "assistant";
  text: string;
}

export interface AgentSessionDetail {
  id: number | string;
  title: string;
  transcript: TranscriptEntry[];
}

export interface AgentToolCallLog {
  id?: number;
  tool_name: string;
  input: unknown;
  output_preview?: string;
  is_error: boolean;
  duration_ms?: number;
  created_at?: string;
}

export interface AgentRun {
  id: number;
  session_id: number | string;
  user_id: number;
  user_email?: string;
  role?: string;
  model: string;
  stop_reason: string | null;
  steps: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  error: string | null;
  created_at: string;
  tool_calls?: AgentToolCallLog[];
}
