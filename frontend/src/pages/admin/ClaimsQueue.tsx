import { useState, type FormEvent } from "react";
import { errMsg } from "../../api/client";
import { claimApi } from "../../api/services";
import type { Claim } from "../../api/types";
import { ClaimTimeline } from "../../components/ClaimTimeline";
import { Card, ErrorBox, Field, FraudBadge, KeyValues, Loadable, Modal, PageHeader, StatusBadge } from "../../components/ui";
import { date, label, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

const STATUSES = ["", "submitted", "under_review", "approved", "rejected", "paid"];

export function ClaimsQueue() {
  const [status, setStatus] = useState("");
  const claims = useAsync(() => claimApi.list(status || undefined), [status]);
  const [selected, setSelected] = useState<number | null>(null);
  const [deciding, setDeciding] = useState<Claim | null>(null);
  const [rowBusy, setRowBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const review = async (c: Claim) => {
    setRowBusy(c.id);
    setError(null);
    try {
      await claimApi.review(c.id);
      claims.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setRowBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Claims queue"
        actions={
          <Field label="Status">
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{s ? label(s) : "All"}</option>
              ))}
            </select>
          </Field>
        }
      />
      <ErrorBox error={error} />
      <Card>
        <Loadable state={claims} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Claim</th>
                    <th>Customer</th>
                    <th>Policy</th>
                    <th>Type</th>
                    <th className="num">Claimed</th>
                    <th>Risk</th>
                    <th>Status</th>
                    <th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {[...list]
                    .sort((a, b) => (b.fraud_score ?? 0) - (a.fraud_score ?? 0) || b.created_at.localeCompare(a.created_at))
                    .map((c) => (
                      <tr key={c.id} className={(c.fraud_score ?? 0) >= 50 ? "row-flagged" : ""}>
                        <td>
                          <button className="link" onClick={() => setSelected(c.id)}>{c.claim_number}</button>
                          <div className="muted small">{date(c.created_at)}</div>
                        </td>
                        <td className="small">{c.customer_email}</td>
                        <td>{c.policy_number}</td>
                        <td>{c.claim_type.replace(/_/g, " ")}</td>
                        <td className="num">{money(c.amount_claimed)}</td>
                        <td>
                          <FraudBadge score={c.fraud_score} />
                          {c.fraud_flags && c.fraud_flags.length > 0 && (
                            <div className="flags">
                              {c.fraud_flags.map((f) => (
                                <span key={f} className="chip chip-warn small">{f}</span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td><StatusBadge status={c.status} /></td>
                        <td className="right nowrap">
                          {c.status === "submitted" && (
                            <button className="btn btn-sm" disabled={rowBusy === c.id} onClick={() => void review(c)}>Review</button>
                          )}
                          {(c.status === "submitted" || c.status === "under_review") && (
                            <button className="btn btn-sm btn-primary" onClick={() => setDeciding(c)}>Decide</button>
                          )}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
      {selected !== null && <ClaimDrawer id={selected} onClose={() => setSelected(null)} />}
      {deciding && (
        <DecisionModal
          claim={deciding}
          onClose={() => setDeciding(null)}
          onDone={() => {
            setDeciding(null);
            claims.reload();
          }}
        />
      )}
    </>
  );
}

function ClaimDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const claim = useAsync(() => claimApi.get(id), [id]);
  return (
    <Modal title="Claim detail" onClose={onClose}>
      <Loadable state={claim}>
        {(c) => (
          <div className="stack">
            <div className="row gap">
              <strong>{c.claim_number}</strong> <StatusBadge status={c.status} /> <FraudBadge score={c.fraud_score} />
            </div>
            <KeyValues
              items={[
                ["Customer", c.customer_email],
                ["Policy", c.policy_number],
                ["Incident", date(c.incident_date)],
                ["Claimed", money(c.amount_claimed)],
                ["Approved", c.approved_amount != null ? money(c.approved_amount) : "—"],
                ["Decided by", c.decided_by ?? "—"],
              ]}
            />
            {c.fraud_flags && c.fraud_flags.length > 0 && (
              <div className="flags">
                {c.fraud_flags.map((f) => <span key={f} className="chip chip-warn small">{f}</span>)}
              </div>
            )}
            <p className="pre-wrap">{c.description}</p>
            {c.decision_notes && <p className="pre-wrap small"><strong>Notes:</strong> {c.decision_notes}</p>}
            <h3>Timeline</h3>
            <ClaimTimeline events={c.events} />
          </div>
        )}
      </Loadable>
    </Modal>
  );
}

function DecisionModal({ claim, onClose, onDone }: { claim: Claim; onClose: () => void; onDone: () => void }) {
  const [decision, setDecision] = useState<"approve" | "reject">("approve");
  const [amount, setAmount] = useState<number | "">(claim.amount_claimed);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await claimApi.decide(claim.id, {
        decision,
        notes,
        ...(decision === "approve" && amount !== "" ? { approved_amount: amount } : {}),
      });
      onDone();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={`Decide ${claim.claim_number}`} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <p className="small muted">
          Claimed {money(claim.amount_claimed)} · <FraudBadge score={claim.fraud_score} />
        </p>
        <fieldset className="segmented">
          <legend className="sr-only">Decision</legend>
          <label className={decision === "approve" ? "on" : ""}>
            <input type="radio" name="decision" checked={decision === "approve"} onChange={() => setDecision("approve")} /> Approve
          </label>
          <label className={decision === "reject" ? "on" : ""}>
            <input type="radio" name="decision" checked={decision === "reject"} onChange={() => setDecision("reject")} /> Reject
          </label>
        </fieldset>
        {decision === "approve" && (
          <Field label="Approved amount (USD)" hint="Capped at min(claimed, coverage − deductible). Approval triggers the payout.">
            <input type="number" min={0} step="0.01" max={claim.amount_claimed} required value={amount} onChange={(e) => setAmount(e.target.value ? Number(e.target.value) : "")} />
          </Field>
        )}
        <Field label="Notes">
          <textarea rows={4} required={decision === "reject"} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder={decision === "reject" ? "Reason for rejection (shared with the customer)" : "Optional notes"} />
        </Field>
        <ErrorBox error={error} />
        <div className="row gap end">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className={`btn ${decision === "approve" ? "btn-primary" : "btn-danger"}`} disabled={busy}>
            {busy ? "Saving…" : decision === "approve" ? "Approve & pay" : "Reject claim"}
          </button>
        </div>
      </form>
    </Modal>
  );
}