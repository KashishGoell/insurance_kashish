import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { billingApi, claimApi, policyApi } from "../api/services";
import type { Role } from "../api/types";
import { date, money } from "../lib/format";

interface Notif {
  id: string;
  tone: "ok" | "warn" | "bad" | "info";
  icon: string;
  title: string;
  body: string;
  to: string;
}

const SEEN_KEY = "insureco.seen-notifs";
const DAY = 86_400_000;

function readSeen(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(SEEN_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

async function clientNotifs(): Promise<Notif[]> {
  const [invoices, claims, policies] = await Promise.all([
    billingApi.invoices().catch(() => []),
    claimApi.list().catch(() => []),
    policyApi.list().catch(() => []),
  ]);
  const now = Date.now();
  const out: Notif[] = [];
  for (const i of invoices.filter((x) => x.status === "open")) {
    const overdue = new Date(i.due_date).getTime() < now;
    out.push({
      id: `inv-${i.id}`,
      tone: overdue ? "bad" : "warn",
      icon: "$",
      title: overdue ? `Invoice ${i.invoice_number} is overdue` : `Invoice ${i.invoice_number} is due`,
      body: `${money(i.amount)} · due ${date(i.due_date)}`,
      to: `/app/billing?pay=${i.id}`,
    });
  }
  for (const c of claims) {
    if (c.status === "approved" || c.status === "paid" || c.status === "rejected" || c.status === "under_review") {
      out.push({
        id: `clm-${c.id}-${c.status}`,
        tone: c.status === "rejected" ? "bad" : c.status === "under_review" ? "info" : "ok",
        icon: c.status === "rejected" ? "✕" : c.status === "under_review" ? "⌕" : "✓",
        title: `Claim ${c.claim_number} ${c.status.replace("_", " ")}`,
        body: c.approved_amount ? `Approved ${money(c.approved_amount)}` : c.claim_type,
        to: `/app/claims/${c.id}`,
      });
    }
  }
  for (const p of policies.filter((x) => x.status === "active")) {
    const days = Math.ceil((new Date(p.end_date).getTime() - now) / DAY);
    if (days >= 0 && days <= 45) {
      out.push({
        id: `ren-${p.id}`,
        tone: "warn",
        icon: "↻",
        title: `${p.policy_number} renews in ${days} day${days === 1 ? "" : "s"}`,
        body: `Ends ${date(p.end_date)}`,
        to: `/app/policies/${p.id}`,
      });
    }
  }
  return out;
}

async function adminNotifs(): Promise<Notif[]> {
  const claims = await claimApi.list().catch(() => []);
  const open = claims.filter((c) => c.status === "submitted" || c.status === "under_review");
  return open
    .sort((a, b) => (b.fraud_score ?? 0) - (a.fraud_score ?? 0))
    .slice(0, 12)
    .map((c) => {
      const flagged = (c.fraud_score ?? 0) >= 50;
      return {
        id: `adm-${c.id}-${c.status}`,
        tone: flagged ? "bad" : c.status === "submitted" ? "info" : "warn",
        icon: flagged ? "⚑" : "✎",
        title: `${c.claim_number} ${flagged ? "flagged for fraud" : c.status === "submitted" ? "awaiting review" : "in review"}`,
        body: `${money(c.amount_claimed)} · ${c.customer_email}${flagged ? ` · risk ${c.fraud_score}` : ""}`,
        to: "/admin/claims",
      } satisfies Notif;
    });
}

export function Notifications({ role }: { role: Role }) {
  const [items, setItems] = useState<Notif[]>([]);
  const [seen, setSeen] = useState<Set<string>>(readSeen);
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    setItems(await (role === "admin" ? adminNotifs() : clientNotifs()));
  }, [role]);

  useEffect(() => {
    void load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !wrap.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const unread = items.filter((n) => !seen.has(n.id)).length;
  const markAll = () => {
    const next = new Set([...seen, ...items.map((n) => n.id)]);
    setSeen(next);
    try {
      localStorage.setItem(SEEN_KEY, JSON.stringify([...next].slice(-300)));
    } catch {
      /* storage unavailable */
    }
  };

  return (
    <div className="popover-wrap" ref={wrap}>
      <button
        className="icon-btn"
        aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`}
        aria-expanded={open}
        onClick={() => {
          setOpen((o) => !o);
          if (!open) void load();
        }}
      >
        🔔{unread > 0 && <span className="dot">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="popover" role="dialog" aria-label="Notifications">
          <div className="popover-head">
            <strong>Notifications</strong>
            {unread > 0 && (
              <button className="link small" onClick={markAll}>
                Mark all read
              </button>
            )}
          </div>
          {items.length === 0 ? (
            <div className="empty">✨ You're all caught up.</div>
          ) : (
            items.map((n) => (
              <Link key={n.id} to={n.to} className="notif" onClick={() => setOpen(false)}>
                <span className={`notif-icon ${n.tone}`} aria-hidden="true">{n.icon}</span>
                <span>
                  <span style={{ fontWeight: seen.has(n.id) ? 500 : 700 }}>{n.title}</span>
                  <br />
                  <span className="muted small">{n.body}</span>
                </span>
              </Link>
            ))
          )}
        </div>
      )}
    </div>
  );
}
