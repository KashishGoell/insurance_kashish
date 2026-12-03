import { useEffect, useRef, useState, type ReactNode } from "react";
import { label as pretty } from "../lib/format";

/** Animates a number from 0 to `value` (respects reduced motion). */
export function CountUp({ value, format = (n) => Math.round(n).toLocaleString(), duration = 900 }: {
  value: number | null | undefined;
  format?: (n: number) => string;
  duration?: number;
}) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (value === null || value === undefined || Number.isNaN(value)) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setShown(value);
      return;
    }
    const start = performance.now();
    const a = from.current;
    let raf = 0;
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setShown(a + (value - a) * eased);
      if (p < 1) raf = requestAnimationFrame(tick);
      else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  if (value === null || value === undefined || Number.isNaN(value)) return <>—</>;
  return <>{format(shown)}</>;
}

/** Single-proportion ring meter (0–1). The number in the centre carries the value; the ring is decoration. */
export function RingMeter({ value, size = 132, stroke = 12, center, caption, tone = "grad" }: {
  value: number;
  size?: number;
  stroke?: number;
  center: ReactNode;
  caption?: string;
  tone?: "grad" | "warn" | "bad";
}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const [v, setV] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setV(Math.max(0, Math.min(1, value))));
    return () => cancelAnimationFrame(id);
  }, [value]);
  const gid = useRef(`rg-${Math.random().toString(36).slice(2, 8)}`).current;
  const stops = tone === "bad" ? ["#fb7185", "#f43f5e"] : tone === "warn" ? ["#fbbf24", "#fb7185"] : ["#8b7bff", "#22d3ee"];
  return (
    <div className="ring" style={{ width: size, height: size }} role="img" aria-label={`${caption ?? "Value"}: ${Math.round(value * 100)}%`}>
      <svg width={size} height={size}>
        <defs>
          <linearGradient id={gid} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={stops[0]} />
            <stop offset="100%" stopColor={stops[1]} />
          </linearGradient>
        </defs>
        <circle className="ring-track" cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} />
        <circle
          className="ring-fill"
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={`url(#${gid})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - v)}
        />
      </svg>
      <div className="ring-center">
        <div className="ring-value">{center}</div>
        {caption && <div className="ring-label">{caption}</div>}
      </div>
    </div>
  );
}

/** Fixed entity → series slot, so a line keeps its colour everywhere. */
const SLOT: Record<string, number> = { auto: 1, home: 2, health: 3, life: 4 };

/** Part-of-whole as one segmented bar + legend with values (identity never by colour alone). */
export function SegmentBar({ data, format = (n) => n.toLocaleString(), order }: {
  data: Record<string, number> | undefined;
  format?: (n: number) => string;
  order?: string[];
}) {
  const keys = order ?? Object.keys(data ?? {});
  const entries = keys.map((k) => [k, data?.[k] ?? 0] as const).filter(([, v]) => v > 0);
  const total = entries.reduce((s, [, v]) => s + v, 0);
  if (total === 0) return <p className="muted">No data yet.</p>;
  const color = (k: string, i: number) => `var(--series-${SLOT[k] ?? (i % 4) + 1})`;
  return (
    <>
      <div className="segbar" role="img" aria-label={entries.map(([k, v]) => `${pretty(k)} ${format(v)}`).join(", ")}>
        {entries.map(([k, v], i) => (
          <span key={k} style={{ width: `${(v / total) * 100}%`, background: color(k, i) }} title={`${pretty(k)}: ${format(v)} (${Math.round((v / total) * 100)}%)`} />
        ))}
      </div>
      <ul className="legend">
        {entries.map(([k, v], i) => (
          <li key={k}>
            <span className="swatch" style={{ background: color(k, i) }} />
            {pretty(k)}
            <span className="lv">{format(v)}</span>
            <span className="lp">{Math.round((v / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </>
  );
}
