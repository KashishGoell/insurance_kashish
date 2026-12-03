import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { errMsg } from "../../api/client";
import { billingApi } from "../../api/services";
import type { Invoice } from "../../api/types";
import { Card, ErrorBox, Field, Loadable, Modal, Notice, PageHeader, StatusBadge } from "../../components/ui";
import { date, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function Billing() {
  const invoices = useAsync(() => billingApi.invoices());
  const payouts = useAsync(() => billingApi.payouts());
  const [params, setParams] = useSearchParams();
  const [paying, setPaying] = useState<Invoice | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    const id = Number(params.get("pay"));
    if (id && invoices.data) {
      const inv = invoices.data.find((i) => i.id === id && i.status === "open");
      if (inv) setPaying(inv);
    }
  }, [params, invoices.data]);

  const close = () => {
    setPaying(null);
    if (params.get("pay")) setParams({}, { replace: true });
  };

  return (
    <>
      <PageHeader title="Billing" subtitle="Invoices, payments and claim payouts" />
      {success && <Notice tone="ok">{success}</Notice>}
      <Card title="Invoices">
        <Loadable state={invoices} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Invoice</th>
                    <th>Policy</th>
                    <th className="num">Amount</th>
                    <th>Due</th>
                    <th>Status</th>
                    <th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((i) => (
                    <tr key={i.id}>
                      <td>{i.invoice_number}</td>
                      <td>{i.policy_number}</td>
                      <td className="num">{money(i.amount)}</td>
                      <td>{i.status === "paid" ? <span className="muted small">paid {date(i.paid_at)}</span> : date(i.due_date)}</td>
                      <td><StatusBadge status={i.status} /></td>
                      <td className="right">
                        {i.status === "open" && (
                          <button className="btn btn-sm btn-primary" onClick={() => setPaying(i)}>Pay</button>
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
      <Card title="Claim payouts">
        <Loadable state={payouts} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Payout</th>
                    <th>Claim</th>
                    <th className="num">Amount</th>
                    <th>Date</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((p) => (
                    <tr key={p.id}>
                      <td>{p.payout_number ?? p.reference ?? `#${p.id}`}</td>
                      <td>{p.claim_number}</td>
                      <td className="num">{money(p.amount)}</td>
                      <td>{date(p.created_at)}</td>
                      <td><StatusBadge status={p.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
      {paying && (
        <PayModal
          invoice={paying}
          onClose={close}
          onPaid={() => {
            setSuccess(`Payment received for ${paying.invoice_number}. Your policy ${paying.policy_number} is now active.`);
            close();
            invoices.reload();
          }}
        />
      )}
    </>
  );
}

function PayModal({ invoice, onClose, onPaid }: { invoice: Invoice; onClose: () => void; onPaid: () => void }) {
  const [card, setCard] = useState("");
  const [expiry, setExpiry] = useState("");
  const [cvc, setCvc] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const formatCard = (v: string) => v.replace(/\D/g, "").slice(0, 19).replace(/(.{4})/g, "$1 ").trim();
  const formatExpiry = (v: string) => {
    const d = v.replace(/\D/g, "").slice(0, 4);
    return d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await billingApi.pay(invoice.id, { card_number: card.replace(/\s/g, ""), expiry, cvc });
      onPaid();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={`Pay ${invoice.invoice_number}`} onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <p>
          Amount due: <strong>{money(invoice.amount)}</strong> for policy {invoice.policy_number}
        </p>
        <Field label="Card number">
          <input inputMode="numeric" autoComplete="cc-number" required placeholder="4242 4242 4242 4242" value={card} onChange={(e) => setCard(formatCard(e.target.value))} />
        </Field>
        <div className="row gap">
          <Field label="Expiry (MM/YY)">
            <input inputMode="numeric" autoComplete="cc-exp" required placeholder="12/30" pattern="\d{2}/\d{2}" value={expiry} onChange={(e) => setExpiry(formatExpiry(e.target.value))} />
          </Field>
          <Field label="CVC">
            <input inputMode="numeric" autoComplete="cc-csc" required placeholder="123" pattern="\d{3,4}" maxLength={4} value={cvc} onChange={(e) => setCvc(e.target.value.replace(/\D/g, ""))} />
          </Field>
        </div>
        <Notice tone="info">
          <span className="small">
            Test cards: <code>4242 4242 4242 4242</code> approves · <code>4000 0000 0000 0002</code> declines. Only the last 4 digits are stored.
          </span>
        </Notice>
        <ErrorBox error={error} />
        <div className="row gap end">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Processing…" : `Pay ${money(invoice.amount)}`}</button>
        </div>
      </form>
    </Modal>
  );
}