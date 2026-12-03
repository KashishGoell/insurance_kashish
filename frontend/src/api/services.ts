import { api, qs } from "./client";
import type {
  AcceptQuoteResponse,
  AgentRun,
  AgentSessionDetail,
  AgentSessionSummary,
  BillingStats,
  ChatResponse,
  Claim,
  ClaimCreate,
  ClaimStats,
  Invoice,
  PayInvoiceRequest,
  Payout,
  PendingAction,
  Policy,
  PolicyStats,
  Product,
  Quote,
  QuoteCreate,
  TokenResponse,
  User,
} from "./types";

export const authApi = {
  login: (email: string, password: string) =>
    api<TokenResponse>("/api/auth/login", { body: { email, password }, auth: false }),
  register: (email: string, name: string, password: string) =>
    api<TokenResponse>("/api/auth/register", { body: { email, name, password }, auth: false }),
  me: () => api<User>("/api/auth/me"),
  users: () => api<User[]>("/api/auth/users"),
};

export const productApi = {
  list: (includeInactive = false) =>
    api<Product[]>(`/api/products${qs({ include_inactive: includeInactive || undefined })}`),
  get: (code: string) => api<Product>(`/api/products/${encodeURIComponent(code)}`),
  create: (p: Omit<Product, "id" | "active">) => api<Product>("/api/products", { body: p }),
  update: (code: string, patch: Partial<Product>) =>
    api<Product>(`/api/products/${encodeURIComponent(code)}`, { method: "PATCH", body: patch }),
};

export const policyApi = {
  list: (filters: { customer_id?: number; status?: string } = {}) => api<Policy[]>(`/api/policies${qs(filters)}`),
  get: (id: number) => api<Policy>(`/api/policies/${id}`),
  cancel: (id: number) => api<Policy>(`/api/policies/${id}/cancel`, { method: "POST" }),
  stats: () => api<PolicyStats>("/api/policies/stats"),
};

export const quoteApi = {
  create: (q: QuoteCreate) => api<Quote>("/api/quotes", { body: q }),
  list: () => api<Quote[]>("/api/quotes"),
  get: (id: number) => api<Quote>(`/api/quotes/${id}`),
  accept: (id: number) => api<AcceptQuoteResponse>(`/api/quotes/${id}/accept`, { method: "POST" }),
};

export const claimApi = {
  create: (c: ClaimCreate) => api<Claim>("/api/claims", { body: c }),
  list: (status?: string) => api<Claim[]>(`/api/claims${qs({ status })}`),
  get: (id: number) => api<Claim>(`/api/claims/${id}`),
  review: (id: number) => api<Claim>(`/api/claims/${id}/review`, { method: "POST" }),
  decide: (id: number, body: { decision: "approve" | "reject"; approved_amount?: number; notes: string }) =>
    api<Claim>(`/api/claims/${id}/decision`, { body }),
  stats: () => api<ClaimStats>("/api/claims/stats"),
};

export const billingApi = {
  invoices: () => api<Invoice[]>("/api/billing/invoices"),
  pay: (id: number, body: PayInvoiceRequest) => api<unknown>(`/api/billing/invoices/${id}/pay`, { body }),
  payouts: () => api<Payout[]>("/api/billing/payouts"),
  stats: () => api<BillingStats>("/api/billing/stats"),
};

export const agentApi = {
  chat: (message: string, session_id?: number | string | null) =>
    api<ChatResponse>("/api/agent/chat", { body: session_id ? { message, session_id } : { message } }),
  sessions: () => api<AgentSessionSummary[]>("/api/agent/sessions"),
  session: (id: number | string) => api<AgentSessionDetail>(`/api/agent/sessions/${id}`),
  confirm: (id: number) => api<PendingAction>(`/api/agent/actions/${id}/confirm`, { method: "POST" }),
  reject: (id: number) => api<PendingAction>(`/api/agent/actions/${id}/reject`, { method: "POST" }),
  runs: () => api<AgentRun[]>("/api/agent/runs"),
};