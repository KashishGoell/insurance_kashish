import type { ClaimEvent } from "../api/types";
import { dateTime, label } from "../lib/format";

export function ClaimTimeline({ events }: { events: ClaimEvent[] | undefined }) {
  if (!events || events.length === 0) return <p className="muted">No events yet.</p>;
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={i}>
          <div className="timeline-dot" aria-hidden="true" />
          <div>
            <strong>{label(e.status)}</strong> <span className="muted small">{dateTime(e.created_at)}{e.actor ? ` · ${e.actor}` : ""}</span>
            {e.note && <p className="small">{e.note}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}