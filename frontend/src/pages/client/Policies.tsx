import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { errMsg } from "../../api/client";
import { claimApi, policyApi } from "../../api/services";
import { Card, ErrorBox, KeyValues, Loadable, Modal, PageHeader, Spinner, StatusBadge } from "../../components/ui";
import { date, label, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function MyPolicies() {
  const policies = useAsync(() => policyApi.list());
  return (
    <>
      <PageHeader title="My policies" actions={<Link className="btn btn-primary" to="/app/quote">New quote</Link>} />
      <Card>
        <Loadable state={policies} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Policy</th>
                    <th>Product</th>
                    <th className="num">Coverage</th>
                    <th className="num">Premium</th>
                    <th>Term</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((p) => (
                    <tr key={p.id}>
                      <td><Link to={`/app/policies/${p.id}`}>{p.policy_number}</Link></td>
                      <td>{p.product_code} <span className="muted small">({label(p.line)})</span></td>
                      <td className="num">{money(p.coverage_amount)}</td>
                      <td className="num">{money(p.premium)}</td>
                      <td className="small">{date(p.start_date)} – {date(p.end_date)}</td>
                      <td><StatusBadge status={p.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
    </>
  );
}

export function PolicyDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const policyId = Number(id);
  const policy = useAsync(() => policyApi.get(policyId), [policyId]);
  const claims = useAsync(async () => (await claimApi.list()).filter((c) => c.policy_id === policyId), [policyId]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cancel = async () => {
    setBusy(true);
    setError(null);
    try {
      policy.setData(await policyApi.cancel(policyId));
      setConfirm(false);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  if (policy.loading && !policy.data) return <Spinner />;
  if (policy.error) return <ErrorBox error={policy.error} onRetry={policy.reload} />;
  const p = policy.data!;

  return (
    <>
      <PageHeader
        title={p.policy_number}
        subtitle={`${p.product_code} · ${label(p.line)} insurance`}
        actions={
          <>
            <button className="btn btn-ghost" onClick={() => navigate("/app/policies")}>Back</button>
            {p.status === "active" && <Link className="btn btn-primary" to={`/app/claims/new?policy=${p.id}`}>File a claim</Link>}
            {(p.status === "active" || p.status === "pending_payment") && (
              <button className="btn btn-danger" onClick={() => setConfirm(true)}>Cancel policy</button>
            )}
          </>
        }
      />
      <div className="grid-2">
        <Card title="Details" actions={<StatusBadge status={p.status} />}>
          <KeyValues
            items={[
              ["Coverage", money(p.coverage_amount)],
              ["Deductible", money(p.deductible)],
              ["Premium", `${money(p.premium)} / ${p.term_months} months`],
              ["Start", date(p.start_date)],
              ["End", date(p.end_date)],
              ["Issued", date(p.created_at)],
            ]}
          />
          {p.status === "pending_payment" && (
            <p className="small">Awaiting first payment — <Link to="/app/billing">go to billing</Link>.</p>
          )}
        </Card>
        <Card title="Risk profile">
          <KeyValues items={Object.entries(p.risk_data ?? {}).map(([k, v]) => [label(k), typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)])} />
        </Card>
      </div>
      <Card title="Claims on this policy">
        <Loadable state={claims} empty={(d) => d.length === 0}>
          {(list) => (
            <ul className="list">
              {list.map((c) => (
                <li key={c.id}>
                  <Link to={`/app/claims/${c.id}`}>{c.claim_number} · {c.claim_type}</Link>
                  <span className="row gap-sm">{money(c.amount_claimed)} <StatusBadge status={c.status} /></span>
                </li>
              ))}
            </ul>
          )}
        </Loadable>
      </Card>
      {confirm && (
        <Modal title="Cancel policy?" onClose={() => setConfirm(false)}>
          <p>Cancelling <strong>{p.policy_number}</strong> ends your coverage immediately. This can't be undone.</p>
          <ErrorBox error={error} />
          <div className="row gap end">
            <button className="btn btn-ghost" onClick={() => setConfirm(false)}>Keep policy</button>
            <button className="btn btn-danger" disabled={busy} onClick={() => void cancel()}>{busy ? "Cancelling…" : "Cancel policy"}</button>
          </div>
        </Modal>
      )}
    </>
  );
}