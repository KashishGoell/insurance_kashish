import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { errMsg } from "../../api/client";
import { claimApi, policyApi } from "../../api/services";
import { ClaimTimeline } from "../../components/ClaimTimeline";
import { Card, Empty, ErrorBox, Field, KeyValues, Loadable, PageHeader, Spinner, StatusBadge } from "../../components/ui";
import { date, money, todayIso } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

const CLAIM_TYPES = ["collision", "theft", "fire", "water_damage", "storm", "medical", "liability", "death", "other"];

export function MyClaims() {
  const claims = useAsync(() => claimApi.list());
  return (
    <>
      <PageHeader title="Claims" actions={<Link className="btn btn-primary" to="/app/claims/new">File a claim</Link>} />
      <Card>
        <Loadable state={claims} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Claim</th>
                    <th>Policy</th>
                    <th>Type</th>
                    <th>Incident</th>
                    <th className="num">Claimed</th>
                    <th className="num">Approved</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {[...list].sort((a, b) => b.created_at.localeCompare(a.created_at)).map((c) => (
                    <tr key={c.id}>
                      <td><Link to={`/app/claims/${c.id}`}>{c.claim_number}</Link></td>
                      <td>{c.policy_number}</td>
                      <td>{c.claim_type.replace(/_/g, " ")}</td>
                      <td>{date(c.incident_date)}</td>
                      <td className="num">{money(c.amount_claimed)}</td>
                      <td className="num">{c.approved_amount != null ? money(c.approved_amount) : "—"}</td>
                      <td><StatusBadge status={c.status} /></td>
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

export function NewClaim() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const policies = useAsync(() => policyApi.list({ status: "active" }));
  const active = useMemo(() => (policies.data ?? []).filter((p) => p.status === "active"), [policies.data]);
  const [policyId, setPolicyId] = useState<number | "">(params.get("policy") ? Number(params.get("policy")) : "");
  const [incident, setIncident] = useState(todayIso());
  const [type, setType] = useState("collision");
  const [amount, setAmount] = useState<number | "">("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selected = active.find((p) => p.id === policyId);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (policyId === "" || amount === "") return;
    setBusy(true);
    setError(null);
    try {
      const c = await claimApi.create({ policy_id: policyId, incident_date: incident, claim_type: type, description, amount_claimed: amount });
      navigate(`/app/claims/${c.id}`, { replace: true });
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title="File a claim" subtitle="Tell us what happened — we'll keep you updated at every step." />
      <Card>
        {policies.loading && !policies.data ? (
          <Spinner />
        ) : policies.error ? (
          <ErrorBox error={policies.error} onRetry={policies.reload} />
        ) : active.length === 0 ? (
          <Empty>You need an active policy to file a claim. <Link to="/app/policies">View your policies</Link>.</Empty>
        ) : (
          <form className="form-grid" onSubmit={submit}>
            <Field label="Policy">
              <select required value={policyId} onChange={(e) => setPolicyId(e.target.value ? Number(e.target.value) : "")}>
                <option value="">Select a policy…</option>
                {active.map((p) => (
                  <option key={p.id} value={p.id}>{p.policy_number} · {p.product_code} (cover {money(p.coverage_amount)})</option>
                ))}
              </select>
            </Field>
            <Field label="Incident date" hint={selected ? `Policy term ${date(selected.start_date)} – ${date(selected.end_date)}` : undefined}>
              <input type="date" required max={todayIso()} value={incident} onChange={(e) => setIncident(e.target.value)} />
            </Field>
            <Field label="Claim type">
              <select value={type} onChange={(e) => setType(e.target.value)}>
                {CLAIM_TYPES.map((t) => (
                  <option key={t} value={t}>{t.replace(/_/g, " ")}</option>
                ))}
              </select>
            </Field>
            <Field label="Amount claimed (USD)" hint={selected ? `Max ${money(selected.coverage_amount)}` : undefined}>
              <input type="number" required min={1} step="0.01" max={selected?.coverage_amount} value={amount} onChange={(e) => setAmount(e.target.value ? Number(e.target.value) : "")} />
            </Field>
            <Field label="What happened?" hint="Include where, when and how — detailed descriptions are processed faster.">
              <textarea required rows={5} minLength={10} maxLength={4000} value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
            <ErrorBox error={error} />
            <div className="form-actions">
              <button className="btn btn-ghost" type="button" onClick={() => navigate(-1)}>Cancel</button>
              <button className="btn btn-primary" disabled={busy}>{busy ? "Submitting…" : "Submit claim"}</button>
            </div>
          </form>
        )}
      </Card>
    </>
  );
}

export function ClaimDetail() {
  const { id } = useParams();
  const claim = useAsync(() => claimApi.get(Number(id)), [id]);
  if (claim.loading && !claim.data) return <Spinner />;
  if (claim.error) return <ErrorBox error={claim.error} onRetry={claim.reload} />;
  const c = claim.data!;
  return (
    <>
      <PageHeader title={c.claim_number} subtitle={`Policy ${c.policy_number}`} actions={<Link className="btn btn-ghost" to="/app/claims">Back</Link>} />
      <div className="grid-2">
        <Card title="Claim" actions={<StatusBadge status={c.status} />}>
          <KeyValues
            items={[
              ["Type", c.claim_type.replace(/_/g, " ")],
              ["Incident date", date(c.incident_date)],
              ["Amount claimed", money(c.amount_claimed)],
              ["Approved amount", c.approved_amount != null ? money(c.approved_amount) : "—"],
              ["Filed", date(c.created_at)],
            ]}
          />
          <h3>Description</h3>
          <p className="pre-wrap">{c.description}</p>
          {c.decision_notes && (
            <>
              <h3>Decision notes</h3>
              <p className="pre-wrap">{c.decision_notes}</p>
            </>
          )}
        </Card>
        <Card title="Timeline">
          <ClaimTimeline events={c.events} />
        </Card>
      </div>
    </>
  );
}