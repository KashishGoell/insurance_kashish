import { useState, type FormEvent } from "react";
import { errMsg } from "../../api/client";
import { productApi } from "../../api/services";
import type { Line, Product } from "../../api/types";
import { Card, ErrorBox, Field, Loadable, Modal, PageHeader, StatusBadge } from "../../components/ui";
import { label, money } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

const parseList = (s: string) =>
  s
    .split(",")
    .map((x) => Number(x.trim()))
    .filter((n) => !Number.isNaN(n) && String(n) !== "");

export function AdminProducts() {
  const products = useAsync(() => productApi.list(true));
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = async (p: Product) => {
    setBusy(p.code);
    setError(null);
    try {
      await productApi.update(p.code, { active: !p.active });
      products.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Products" actions={<button className="btn btn-primary" onClick={() => setCreating(true)}>New product</button>} />
      <ErrorBox error={error} />
      <Card>
        <Loadable state={products} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Name</th>
                    <th>Line</th>
                    <th className="num">Base rate / 100k</th>
                    <th>Coverage options</th>
                    <th>Deductibles</th>
                    <th>Status</th>
                    <th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((p) => (
                    <tr key={p.code}>
                      <td><code>{p.code}</code></td>
                      <td>
                        {p.name}
                        <div className="muted small">{p.description}</div>
                      </td>
                      <td>{label(p.line)}</td>
                      <td className="num">{money(p.base_rate)}</td>
                      <td className="small">{p.coverage_options.map((c) => money(c)).join(", ")}</td>
                      <td className="small">{p.deductible_options.map((c) => money(c)).join(", ")}</td>
                      <td><StatusBadge status={p.active ? "active" : "cancelled"} /></td>
                      <td className="right">
                        <button className="btn btn-sm" disabled={busy === p.code} onClick={() => void toggle(p)}>
                          {p.active ? "Deactivate" : "Activate"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
      {creating && (
        <CreateProduct
          onClose={() => setCreating(false)}
          onCreated={() => {
            setCreating(false);
            products.reload();
          }}
        />
      )}
    </>
  );
}

function CreateProduct({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [line, setLine] = useState<Line>("auto");
  const [description, setDescription] = useState("");
  const [baseRate, setBaseRate] = useState<number | "">("");
  const [coverage, setCoverage] = useState("50000, 100000, 250000");
  const [deductibles, setDeductibles] = useState("0, 500, 1000");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const coverage_options = parseList(coverage);
    const deductible_options = parseList(deductibles);
    if (!coverage_options.length || !deductible_options.length) {
      setError("Enter at least one coverage and one deductible option (comma-separated numbers).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await productApi.create({
        code: code.trim().toUpperCase(),
        name,
        line,
        description,
        base_rate: Number(baseRate),
        coverage_options,
        deductible_options,
      });
      onCreated();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="New product" onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <div className="row gap">
          <Field label="Code">
            <input required pattern="[A-Za-z0-9\-]+" placeholder="AUTO-PREMIUM" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <Field label="Line">
            <select value={line} onChange={(e) => setLine(e.target.value as Line)}>
              {(["auto", "home", "health", "life"] as Line[]).map((l) => (
                <option key={l} value={l}>{label(l)}</option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Name">
          <input required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Description">
          <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label="Base rate (annual premium per $100k coverage)">
          <input type="number" min={0.01} step="0.01" required value={baseRate} onChange={(e) => setBaseRate(e.target.value ? Number(e.target.value) : "")} />
        </Field>
        <Field label="Coverage options" hint="Comma-separated amounts">
          <input required value={coverage} onChange={(e) => setCoverage(e.target.value)} />
        </Field>
        <Field label="Deductible options" hint="Comma-separated amounts">
          <input required value={deductibles} onChange={(e) => setDeductibles(e.target.value)} />
        </Field>
        <ErrorBox error={error} />
        <div className="row gap end">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Creating…" : "Create product"}</button>
        </div>
      </form>
    </Modal>
  );
}