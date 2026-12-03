import { useState } from "react";
import { policyApi } from "../../api/services";
import { Card, Field, Loadable, PageHeader, StatusBadge } from "../../components/ui";
import { date, label, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function AdminPolicies() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const policies = useAsync(() => policyApi.list({ status: status || undefined }), [status]);
  const q = search.trim().toLowerCase();

  return (
    <>
      <PageHeader
        title="Policies"
        actions={
          <>
            <Field label="Search">
              <input type="search" placeholder="Policy #, email, product" value={search} onChange={(e) => setSearch(e.target.value)} />
            </Field>
            <Field label="Status">
              <select value={status} onChange={(e) => setStatus(e.target.value)}>
                {["", "pending_payment", "active", "cancelled", "expired"].map((s) => (
                  <option key={s} value={s}>{s ? label(s) : "All"}</option>
                ))}
              </select>
            </Field>
          </>
        }
      />
      <Card>
        <Loadable state={policies} empty={(d) => d.length === 0}>
          {(list) => {
            const rows = list.filter(
              (p) => !q || [p.policy_number, p.customer_email, p.product_code].some((v) => v.toLowerCase().includes(q)),
            );
            return (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Policy</th>
                      <th>Customer</th>
                      <th>Product</th>
                      <th className="num">Coverage</th>
                      <th className="num">Deductible</th>
                      <th className="num">Premium</th>
                      <th>Term</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((p) => (
                      <tr key={p.id}>
                        <td>{p.policy_number}</td>
                        <td className="small">{p.customer_email}</td>
                        <td>{p.product_code}</td>
                        <td className="num">{money(p.coverage_amount)}</td>
                        <td className="num">{money(p.deductible)}</td>
                        <td className="num">{money(p.premium)}</td>
                        <td className="small">{date(p.start_date)} – {date(p.end_date)}</td>
                        <td><StatusBadge status={p.status} /></td>
                      </tr>
                    ))}
                    {rows.length === 0 && (
                      <tr><td colSpan={8} className="muted center">No matches.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            );
          }}
        </Loadable>
      </Card>
    </>
  );
}