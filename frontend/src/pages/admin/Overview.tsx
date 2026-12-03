import { Link } from "react-router-dom";
import { billingApi, claimApi, policyApi } from "../../api/services";
import { Card, ErrorBox, PageHeader, Spinner, Stat } from "../../components/ui";
import { CountUp, RingMeter, SegmentBar } from "../../components/viz";
import { label, money, moneyShort } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

function settle<T>(p: Promise<T>): Promise<T | null> {
  return p.catch(() => null);
}

function Breakdown({ data }: { data: Record<string, number> | undefined }) {
  const entries = Object.entries(data ?? {});
  const max = Math.max(1, ...entries.map(([, v]) => v));
  if (entries.length === 0) return <p className="muted">No data.</p>;
  return (
    <ul className="bars">
      {entries.map(([k, v]) => (
        <li key={k} title={`${label(k)}: ${v}`}>
          <span className="bar-label">{label(k)}</span>
          <span className="bar-track" aria-hidden="true"><span className="bar-fill" style={{ width: `${(v / max) * 100}%` }} /></span>
          <span className="bar-value">{v}</span>
        </li>
      ))}
    </ul>
  );
}

export function AdminOverview() {
  const stats = useAsync(async () => {
    const [policies, claims, billing] = await Promise.all([settle(policyApi.stats()), settle(claimApi.stats()), settle(billingApi.stats())]);
    if (!policies && !claims && !billing) throw new Error("Could not load stats from any service.");
    return { policies, claims, billing };
  });

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Portfolio, claims and billing health — live"
        actions={
          <>
            <button className="btn" onClick={stats.reload}>↻ Refresh</button>
            <Link className="btn btn-primary" to="/admin/claims">✎ Claims queue</Link>
          </>
        }
      />
      <ErrorBox error={stats.error} onRetry={stats.reload} />
      {stats.loading && !stats.data ? (
        <Spinner />
      ) : stats.data ? (
        (() => {
          const { policies, claims, billing } = stats.data;
          const lossRatio = billing && billing.premium_collected > 0 ? billing.payouts_total / billing.premium_collected : null;
          const approval = claims && claims.total_claimed > 0 ? claims.total_approved / claims.total_claimed : null;
          const flaggedShare = claims && claims.total > 0 ? claims.flagged / claims.total : 0;
          return (
            <>
              <div className="grid-3">
                <section className="card hero">
                  <RingMeter
                    value={lossRatio ?? 0}
                    center={lossRatio === null ? "—" : <CountUp value={lossRatio * 100} format={(n) => `${n.toFixed(0)}%`} />}
                    caption="Loss ratio"
                    tone={lossRatio === null || lossRatio < 0.6 ? "grad" : lossRatio < 0.9 ? "warn" : "bad"}
                  />
                  <div>
                    <h2>{lossRatio === null ? "No premium collected yet" : lossRatio < 0.6 ? "Healthy book" : lossRatio < 0.9 ? "Watch claims cost" : "Losses exceed target"}</h2>
                    <p className="muted small">Payouts ÷ premium collected. Under 60% is healthy.</p>
                  </div>
                </section>
                <section className="card hero">
                  <RingMeter
                    value={flaggedShare}
                    center={<CountUp value={claims?.flagged ?? 0} />}
                    caption="Flagged"
                    tone={flaggedShare > 0.2 ? "bad" : flaggedShare > 0 ? "warn" : "grad"}
                  />
                  <div>
                    <h2>Fraud watch</h2>
                    <p className="muted small">
                      {claims?.flagged ?? 0} of {claims?.total ?? 0} claims scored 50+ on fraud risk.
                    </p>
                    <Link className="small" to="/admin/claims">Review queue →</Link>
                  </div>
                </section>
                <section className="card hero">
                  <RingMeter
                    value={approval ?? 0}
                    center={approval === null ? "—" : <CountUp value={approval * 100} format={(n) => `${n.toFixed(0)}%`} />}
                    caption="Paid out"
                  />
                  <div>
                    <h2>Approval rate</h2>
                    <p className="muted small">Approved ÷ claimed amount across all claims.</p>
                  </div>
                </section>
              </div>

              <div className="stats">
                <Stat label="Policies" value={<CountUp value={policies?.total} />} hint={`${policies?.by_status?.active ?? 0} active`} />
                <Stat label="Active premium" value={<CountUp value={policies?.active_premium} format={money} />} />
                <Stat label="Premium collected" value={<CountUp value={billing?.premium_collected} format={money} />} />
                <Stat label="Outstanding" value={<CountUp value={billing?.outstanding} format={money} />} />
                <Stat label="Claims" value={<CountUp value={claims?.total} />} hint={`${claims?.flagged ?? 0} flagged for fraud`} />
                <Stat label="Claimed" value={<CountUp value={claims?.total_claimed} format={moneyShort} />} hint={`${money(claims?.total_approved)} approved`} />
                <Stat label="Payouts" value={<CountUp value={billing?.payouts_total} format={money} />} />
              </div>
              <div className="grid-2">
                <Card title="Policies by line">
                  <SegmentBar data={policies?.by_line} order={["auto", "home", "health", "life"]} />
                </Card>
                <Card title="Policies by status"><Breakdown data={policies?.by_status} /></Card>
                <Card title="Claims by status" actions={<Link className="small" to="/admin/claims">Claims queue</Link>}>
                  <Breakdown data={claims?.by_status} />
                </Card>
                <Card title="Invoices by status"><Breakdown data={billing?.invoices_by_status} /></Card>
              </div>
            </>
          );
        })()
      ) : null}
    </>
  );
}
