import { Fragment, useState } from "react";
import { agentApi } from "../../api/services";
import { Badge, Card, Loadable, PageHeader } from "../../components/ui";
import { dateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function AgentAudit() {
  const runs = useAsync(() => agentApi.runs());
  const [open, setOpen] = useState<number | null>(null);

  return (
    <>
      <PageHeader title="Agent audit log" subtitle="Every agent run, its tool calls, token usage and outcome" actions={<button className="btn" onClick={runs.reload}>Refresh</button>} />
      <Card>
        <Loadable state={runs} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th><span className="sr-only">Expand</span></th>
                    <th>Time</th>
                    <th>User</th>
                    <th>Model</th>
                    <th className="num">Steps</th>
                    <th className="num">Tokens in / out</th>
                    <th className="num">Latency</th>
                    <th>Stop reason</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((r) => {
                    const isOpen = open === r.id;
                    const calls = r.tool_calls ?? [];
                    return (
                      <Fragment key={r.id}>
                        <tr className={r.error ? "row-flagged" : ""}>
                          <td>
                            <button
                              className="btn btn-ghost btn-sm"
                              aria-expanded={isOpen}
                              aria-label={`${isOpen ? "Collapse" : "Expand"} tool calls for run ${r.id}`}
                              onClick={() => setOpen(isOpen ? null : r.id)}
                              disabled={calls.length === 0 && !r.error}
                            >
                              {isOpen ? "▾" : "▸"} {calls.length}
                            </button>
                          </td>
                          <td className="nowrap">{dateTime(r.created_at)}</td>
                          <td className="small">{r.user_email ?? `user #${r.user_id}`}{r.role ? <span className="muted"> · {r.role}</span> : null}</td>
                          <td className="small"><code>{r.model}</code></td>
                          <td className="num">{r.steps}</td>
                          <td className="num">{r.input_tokens.toLocaleString()} / {r.output_tokens.toLocaleString()}</td>
                          <td className="num">{(r.latency_ms / 1000).toFixed(2)}s</td>
                          <td>
                            {r.error ? <Badge tone="bad">error</Badge> : <Badge tone={r.stop_reason === "end_turn" ? "ok" : r.stop_reason === "refusal" ? "bad" : "warn"}>{r.stop_reason ?? "—"}</Badge>}
                          </td>
                        </tr>
                        {isOpen && (
                          <tr className="subrow">
                            <td colSpan={8}>
                              {r.error && <p className="alert alert-error small">{r.error}</p>}
                              {calls.length > 0 && (
                                <table className="table compact">
                                  <thead>
                                    <tr>
                                      <th>Tool</th>
                                      <th>Input</th>
                                      <th>Output (preview)</th>
                                      <th className="num">ms</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {calls.map((c, i) => (
                                      <tr key={c.id ?? i}>
                                        <td>
                                          <code>{c.tool_name}</code> {c.is_error && <Badge tone="bad">error</Badge>}
                                        </td>
                                        <td><pre className="code small">{typeof c.input === "string" ? c.input : JSON.stringify(c.input, null, 2)}</pre></td>
                                        <td><pre className="code small">{c.output_preview ?? ""}</pre></td>
                                        <td className="num">{c.duration_ms ?? "—"}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              )}
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
    </>
  );
}