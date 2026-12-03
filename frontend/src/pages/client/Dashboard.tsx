import { Link } from "react-router-dom";
import { billingApi, claimApi, policyApi } from "../../api/services";
import type { Invoice, Line, Policy } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Card, Empty, ErrorBox, PageHeader, Spinner, Stat, StatusBadge } from "../../components/ui";
import { CountUp, RingMeter, SegmentBar } from "../../components/viz";
import { date, money, moneyShort } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

const LINES: { line: Line; icon: string; pitch: string }[] = [
  { line: "auto", icon: "🚗", pitch: "Cover your car against accidents & theft" },
  { line: "home", icon: "🏠", pitch: "Protect your home and belongings" },
  { line: "health", icon: "🩺", pitch: "Medical bills, sorted" },
  { line: "life", icon: "🛡", pitch: "Look after the people you love" },
];
const DAY = 86_400_000;

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** Transparent heuristic: 70 pts for breadth of cover (lines held / 4) + 30 pts for billing health. */
function protectionScore(active: Policy[], open: Invoice[]) {
  const lines = new Set(active.map((p) => p.line)).size;
  const overdue = open.some((i) => new Date(i.due_date).getTime() < Date.now());
  const billing = open.length === 0 ? 30 : overdue ? 0 : 15;
  return { score: Math.round((lines / 4) * 70 + billing), lines, overdue };
}

export function ClientDashboard() {
  const { user } = useAuth();
  const data = useAsync(async () => {
    const [policies, invoices, claims] = await Promise.all([policyApi.list(), billingApi.invoices(), claimApi.list()]);
    return { policies, invoices, claims };
  });

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${user?.name?.split(" ")[0] ?? ""}`}
        subtitle="Your coverage at a glance"
        actions={<Link className="btn btn-primary" to="/app/quote">✚ Get a quote</Link>}
      />
      <ErrorBox error={data.error} onRetry={data.reload} />
      {data.loading && !data.data ? (
        <Spinner />
      ) : data.data ? (
        (() => {
          const active = data.data.policies.filter((p) => p.status === "active");
          const pending = data.data.policies.filter((p) => p.status === "pending_payment");
          const open = data.data.invoices.filter((i) => i.status === "open");
          const recent = [...data.data.claims].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5);
          const ps = protectionScore(active, open);
          const held = new Set(active.map((p) => p.line));
          const gaps = LINES.filter((l) => !held.has(l.line));
          const coverByLine = active.reduce<Record<string, number>>((m, p) => ({ ...m, [p.line]: (m[p.line] ?? 0) + p.coverage_amount }), {});
          const renewals = [...active]
            .map((p) => {
              const start = new Date(p.start_date).getTime();
              const end = new Date(p.end_date).getTime();
              return { p, days: Math.ceil((end - Date.now()) / DAY), elapsed: Math.min(1, Math.max(0, (Date.now() - start) / (end - start || 1))) };
            })
            .sort((a, b) => a.days - b.days)
            .slice(0, 4);
          const tone = ps.score >= 70 ? "grad" : ps.score >= 40 ? "warn" : "bad";
          return (
            <>
              <section className="card hero">
                <RingMeter value={ps.score / 100} center={<CountUp value={ps.score} />} caption="Protection" tone={tone} />
                <div>
                  <h2>
                    {ps.score >= 85 ? "You're well protected ✨" : ps.score >= 50 ? "Solid cover — a few gaps left" : "Let's get you covered"}
                  </h2>
                  <p className="muted">
                    You hold {ps.lines} of 4 insurance lines
                    {open.length > 0 ? ` and have ${open.length} open invoice${open.length > 1 ? "s" : ""}${ps.overdue ? " (overdue)" : ""}` : " and you're fully paid up"}.
                    <span className="small"> Score = cover breadth (70) + billing health (30).</span>
                  </p>
                  <div className="hero-tips">
                    {gaps.slice(0, 2).map((g) => (
                      <Link key={g.line} className="chip chip-button" to={`/app/quote?line=${g.line}`}>
                        {g.icon} Add {g.line} cover
                      </Link>
                    ))}
                    {open.length > 0 && <Link className="chip chip-button" to="/app/billing">💳 Pay {money(open.reduce((s, i) => s + i.amount, 0))}</Link>}
                    <Link className="chip chip-button" to="/app/assistant">✦ Ask the assistant</Link>
                  </div>
                </div>
              </section>

              <div className="stats">
                <Stat label="Active policies" value={<CountUp value={active.length} />} hint={pending.length ? `${pending.length} awaiting payment` : undefined} />
                <Stat label="Total coverage" value={<CountUp value={active.reduce((s, p) => s + p.coverage_amount, 0)} format={moneyShort} />} />
                <Stat label="Amount due" value={<CountUp value={open.reduce((s, i) => s + i.amount, 0)} format={money} />} hint={`${open.length} open invoice(s)`} />
                <Stat label="Open claims" value={<CountUp value={data.data.claims.filter((c) => ["submitted", "under_review"].includes(c.status)).length} />} />
              </div>

              <div className="grid-2">
                <Card title="Coverage mix" actions={<span className="muted small">by insured amount</span>}>
                  <SegmentBar data={coverByLine} format={moneyShort} order={["auto", "home", "health", "life"]} />
                </Card>
                <Card title="Coverage gaps" actions={<span className="muted small">{gaps.length === 0 ? "none 🎉" : `${gaps.length} line(s) uncovered`}</span>}>
                  {gaps.length === 0 ? (
                    <Empty>You're covered across every line we offer.</Empty>
                  ) : (
                    <div className="gaps">
                      {gaps.map((g) => (
                        <Link key={g.line} className="gap-tile" to={`/app/quote?line=${g.line}`}>
                          <span className="gi" aria-hidden="true">{g.icon}</span>
                          <span>
                            <strong style={{ textTransform: "capitalize" }}>{g.line}</strong>
                            <br />
                            <span className="muted small">{g.pitch}</span>
                          </span>
                          <span className="arrow" aria-hidden="true">→</span>
                        </Link>
                      ))}
                    </div>
                  )}
                </Card>

                <Card title="Upcoming renewals" actions={<Link to="/app/policies" className="small">View all</Link>}>
                  {renewals.length === 0 ? (
                    <Empty>
                      No active policies. {pending.length > 0 ? <Link to="/app/billing">Pay an invoice to activate.</Link> : <Link to="/app/quote">Get a quote.</Link>}
                    </Empty>
                  ) : (
                    <ul className="list">
                      {renewals.map(({ p, days, elapsed }) => (
                        <li key={p.id} style={{ display: "block" }}>
                          <div className="row" style={{ justifyContent: "space-between" }}>
                            <Link to={`/app/policies/${p.id}`}>
                              <strong>{p.policy_number}</strong> · {p.product_code}
                            </Link>
                            <span className={days <= 30 ? "badge badge-warn" : "muted small"}>{days <= 0 ? "ends today" : `${days} days left`}</span>
                          </div>
                          <div className={`progress ${days <= 30 ? "warn" : ""}`} aria-hidden="true">
                            <span style={{ width: `${elapsed * 100}%` }} />
                          </div>
                          <span className="muted small">Cover {money(p.coverage_amount)} · until {date(p.end_date)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>

                <Card title="Open invoices" actions={<Link to="/app/billing" className="small">Billing</Link>}>
                  {open.length === 0 ? (
                    <Empty>You're all paid up. 🎉</Empty>
                  ) : (
                    <ul className="list">
                      {open.map((i) => (
                        <li key={i.id}>
                          <span>
                            <strong>{i.invoice_number}</strong> · {i.policy_number}
                          </span>
                          <span className="row gap-sm">
                            {money(i.amount)} <span className="muted small">due {date(i.due_date)}</span>
                            <Link className="btn btn-sm btn-primary" to={`/app/billing?pay=${i.id}`}>Pay</Link>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>

                <Card title="Recent claims" actions={<Link to="/app/claims" className="small">All claims</Link>}>
                  {recent.length === 0 ? (
                    <Empty>No claims filed.</Empty>
                  ) : (
                    <ul className="list">
                      {recent.map((c) => (
                        <li key={c.id}>
                          <Link to={`/app/claims/${c.id}`}>
                            <strong>{c.claim_number}</strong> · {c.claim_type}
                          </Link>
                          <span className="row gap-sm">
                            {money(c.amount_claimed)} <StatusBadge status={c.status} />
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
                <Card title="Need help?">
                  <p className="muted">Our AI assistant can explain your coverage, compare products, start a quote, or help you file a claim.</p>
                  <div className="row gap-sm">
                    <Link className="btn btn-primary" to="/app/assistant">✦ Open assistant</Link>
                    <Link className="btn" to="/app/claims/new">✎ File a claim</Link>
                  </div>
                </Card>
              </div>
            </>
          );
        })()
      ) : null}
    </>
  );
}
