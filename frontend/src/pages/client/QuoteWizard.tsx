import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { errMsg } from "../../api/client";
import { productApi, quoteApi } from "../../api/services";
import type { AcceptQuoteResponse, Line, Product, Quote } from "../../api/types";
import { Badge, Card, ErrorBox, Field, KeyValues, Loadable, Notice, PageHeader } from "../../components/ui";
import { date, label, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

type RiskField =
  | { key: string; label: string; type: "number"; min?: number; max?: number; default: number; hint?: string }
  | { key: string; label: string; type: "select"; options: string[]; default: string }
  | { key: string; label: string; type: "checkbox"; default: boolean };

const thisYear = new Date().getFullYear();

const RISK_FIELDS: Record<Line, RiskField[]> = {
  auto: [
    { key: "driver_age", label: "Driver age", type: "number", min: 16, max: 100, default: 35 },
    { key: "vehicle_year", label: "Vehicle year", type: "number", min: 1980, max: thisYear + 1, default: thisYear - 4 },
    { key: "accidents_last_5y", label: "At-fault accidents (last 5 years)", type: "number", min: 0, max: 20, default: 0 },
  ],
  home: [
    { key: "property_age", label: "Property age (years)", type: "number", min: 0, max: 300, default: 15 },
    { key: "location_risk", label: "Location risk", type: "select", options: ["low", "medium", "high"], default: "low" },
    { key: "has_alarm", label: "Monitored alarm installed", type: "checkbox", default: false },
  ],
  health: [
    { key: "age", label: "Age", type: "number", min: 0, max: 120, default: 35 },
    { key: "smoker", label: "Smoker", type: "checkbox", default: false },
    { key: "pre_existing_conditions", label: "Pre-existing conditions", type: "number", min: 0, max: 20, default: 0 },
  ],
  life: [
    { key: "age", label: "Age", type: "number", min: 0, max: 120, default: 35 },
    { key: "smoker", label: "Smoker", type: "checkbox", default: false },
  ],
};

const LINE_ICON: Record<Line, string> = { auto: "🚗", home: "🏠", health: "🩺", life: "🛡" };

/** Factors/multipliers render as "× 1.250", amounts as money, anything else verbatim. */
function formatBreakdown(key: string, v: unknown): string {
  if (typeof v === "number") return /factor|multiplier|ratio/i.test(key) ? `× ${v.toFixed(3)}` : money(v);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (v && typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function defaults(line: Line): Record<string, unknown> {
  return Object.fromEntries(RISK_FIELDS[line].map((f) => [f.key, f.default]));
}

export function QuoteWizard() {
  const products = useAsync(() => productApi.list());
  const [params] = useSearchParams();
  const [product, setProduct] = useState<Product | null>(null);
  const preselected = useRef(false);
  const [coverage, setCoverage] = useState<number>(0);
  const [deductible, setDeductible] = useState<number>(0);
  const [term, setTerm] = useState(12);
  const [risk, setRisk] = useState<Record<string, unknown>>({});
  const [quote, setQuote] = useState<Quote | null>(null);
  const [accepted, setAccepted] = useState<AcceptQuoteResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const choose = (p: Product) => {
    setProduct(p);
    setCoverage(p.coverage_options[0] ?? 100000);
    setDeductible(p.deductible_options[0] ?? 0);
    setTerm(12);
    setRisk(defaults(p.line));
    setQuote(null);
    setAccepted(null);
    setError(null);
  };

  // Deep link from the dashboard / command palette: /app/quote?line=home picks the first active product of that line.
  useEffect(() => {
    const line = params.get("line");
    if (preselected.current || !line || !products.data) return;
    preselected.current = true;
    const match = products.data.find((p) => p.line === line && p.active);
    if (match) choose(match);
  }, [products.data, params]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!product) return;
    setBusy(true);
    setError(null);
    try {
      setQuote(
        await quoteApi.create({ product_code: product.code, coverage_amount: coverage, deductible, term_months: term, risk_inputs: risk }),
      );
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const accept = async () => {
    if (!quote) return;
    setBusy(true);
    setError(null);
    try {
      setAccepted(await quoteApi.accept(quote.id));
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const step = accepted ? 4 : quote ? 3 : product ? 2 : 1;
  const breakdown = useMemo(() => Object.entries(quote?.breakdown ?? {}), [quote]);

  return (
    <>
      <PageHeader title="Get a quote" subtitle="Instant pricing from our rating engine" />
      <ol className="steps" aria-label="Quote progress">
        {["Product", "Details", "Your quote", "Done"].map((s, i) => (
          <li key={s} className={step === i + 1 ? "current" : step > i + 1 ? "done" : ""} aria-current={step === i + 1 ? "step" : undefined}>
            {s}
          </li>
        ))}
      </ol>

      <Card title="1. Choose a product">
        <Loadable state={products} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="product-grid" role="radiogroup" aria-label="Products">
              {list.map((p) => (
                <button
                  key={p.code}
                  role="radio"
                  aria-checked={product?.code === p.code}
                  className={`product-tile ${product?.code === p.code ? "selected" : ""}`}
                  onClick={() => choose(p)}
                  disabled={!!accepted}
                >
                  <span className="product-icon" aria-hidden="true">{LINE_ICON[p.line] ?? "◆"}</span>
                  <strong>{p.name}</strong>
                  <span className="muted small">{label(p.line)} · from {money(p.base_rate)}/yr per $100k</span>
                  <span className="small">{p.description}</span>
                </button>
              ))}
            </div>
          )}
        </Loadable>
      </Card>

      {product && !accepted && (
        <Card title="2. Coverage & risk details">
          <form onSubmit={submit} className="form-grid">
            <Field label="Coverage amount">
              <select value={coverage} onChange={(e) => setCoverage(Number(e.target.value))}>
                {product.coverage_options.map((c) => (
                  <option key={c} value={c}>{money(c)}</option>
                ))}
              </select>
            </Field>
            <Field label="Deductible">
              <select value={deductible} onChange={(e) => setDeductible(Number(e.target.value))}>
                {product.deductible_options.map((d) => (
                  <option key={d} value={d}>{money(d)}</option>
                ))}
              </select>
            </Field>
            <Field label="Term">
              <select value={term} onChange={(e) => setTerm(Number(e.target.value))}>
                {[6, 12, 24].map((t) => (
                  <option key={t} value={t}>{t} months</option>
                ))}
              </select>
            </Field>
            {RISK_FIELDS[product.line].map((f) => (
              <Field key={f.key} label={f.label}>
                {f.type === "number" ? (
                  <input
                    type="number"
                    required
                    min={f.min}
                    max={f.max}
                    value={String(risk[f.key] ?? "")}
                    onChange={(e) => setRisk({ ...risk, [f.key]: e.target.value === "" ? "" : Number(e.target.value) })}
                  />
                ) : f.type === "select" ? (
                  <select value={String(risk[f.key])} onChange={(e) => setRisk({ ...risk, [f.key]: e.target.value })}>
                    {f.options.map((o) => (
                      <option key={o} value={o}>{label(o)}</option>
                    ))}
                  </select>
                ) : (
                  <span className="checkbox">
                    <input type="checkbox" checked={Boolean(risk[f.key])} onChange={(e) => setRisk({ ...risk, [f.key]: e.target.checked })} />
                    Yes
                  </span>
                )}
              </Field>
            ))}
            <div className="form-actions">
              <button className="btn btn-primary" disabled={busy}>
                {busy && !quote ? "Calculating…" : quote ? "Recalculate" : "Calculate premium"}
              </button>
            </div>
          </form>
        </Card>
      )}

      <ErrorBox error={error} />

      {quote && !accepted && (
        <Card title="3. Your quote" actions={<Badge tone={quote.eligible ? "ok" : "bad"}>{quote.eligible ? "Eligible" : "Declined"}</Badge>}>
          {quote.eligible ? (
            <>
              <div className="premium">
                <span className="premium-value">{money(quote.premium)}</span>
                <span className="muted"> for {quote.term_months} months · quote {quote.quote_number}</span>
              </div>
              <KeyValues
                items={[
                  ["Coverage", money(quote.coverage_amount)],
                  ["Deductible", money(quote.deductible)],
                  ["Valid until", date(quote.expires_at)],
                ]}
              />
              {breakdown.length > 0 && (
                <details className="breakdown" open>
                  <summary>Premium breakdown</summary>
                  <table className="table compact">
                    <tbody>
                      {breakdown.map(([k, v]) => (
                        <tr key={k}>
                          <th scope="row">{label(k)}</th>
                          <td className="num">{formatBreakdown(k, v)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              )}
              <div className="row gap">
                <button className="btn btn-primary" onClick={() => void accept()} disabled={busy || quote.status !== "open"}>
                  {busy ? "Issuing policy…" : "Accept & buy policy"}
                </button>
              </div>
            </>
          ) : (
            <Notice tone="warn">
              <strong>We can't offer this cover.</strong>
              <ul>
                {quote.decline_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </Notice>
          )}
        </Card>
      )}

      {accepted && (
        <Card title="4. Policy issued">
          <Notice tone="ok">
            Policy <strong>{accepted.policy.policy_number}</strong> created and awaiting first payment. Pay invoice{" "}
            <strong>{accepted.invoice.invoice_number}</strong> ({money(accepted.invoice.amount)}, due {date(accepted.invoice.due_date)}) to activate it.
          </Notice>
          <div className="row gap">
            <Link className="btn btn-primary" to={`/app/billing?pay=${accepted.invoice.id}`}>Pay now</Link>
            <Link className="btn" to={`/app/policies/${accepted.policy.id}`}>View policy</Link>
            <button className="btn btn-ghost" onClick={() => { setProduct(null); setQuote(null); setAccepted(null); }}>New quote</button>
          </div>
        </Card>
      )}
    </>
  );
}