import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { errMsg } from "../api/client";
import { agentApi } from "../api/services";
import type { AgentSessionSummary, PendingAction, ToolCallSummary } from "../api/types";
import { dateTime, label } from "../lib/format";
import { Markdown } from "./Markdown";
import { Badge, ErrorBox, StatusBadge } from "./ui";

interface Msg {
  role: "user" | "assistant";
  text: string;
  toolCalls?: ToolCallSummary[];
  actions?: PendingAction[];
  mode?: string;
  stopReason?: string | null;
}

const SESSION_KEY = (persona: string) => `insureco.chat.${persona}`;

export function Chat({ persona, title, suggestions }: { persona: "client" | "admin"; title: string; suggestions: string[] }) {
  const [sessionId, setSessionId] = useState<number | string | null>(() => localStorage.getItem(SESSION_KEY(persona)));
  const [messages, setMessages] = useState<Msg[]>([]);
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<string | null>(null);
  const [showSessions, setShowSessions] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  const loadSessions = useCallback(() => {
    agentApi.sessions().then(setSessions).catch(() => setSessions([]));
  }, []);

  const openSession = useCallback(
    async (id: number | string) => {
      setError(null);
      try {
        const s = await agentApi.session(id);
        setSessionId(s.id);
        localStorage.setItem(SESSION_KEY(persona), String(s.id));
        setMessages(s.transcript.map((t) => ({ role: t.role, text: t.text })));
        setShowSessions(false);
      } catch (e) {
        localStorage.removeItem(SESSION_KEY(persona));
        setSessionId(null);
        setMessages([]);
        setError(`Could not load conversation: ${errMsg(e)}`);
      }
    },
    [persona],
  );

  useEffect(() => {
    loadSessions();
    const stored = localStorage.getItem(SESSION_KEY(persona));
    if (stored) void openSession(stored);
  }, [persona, loadSessions, openSession]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  const newChat = () => {
    localStorage.removeItem(SESSION_KEY(persona));
    setSessionId(null);
    setMessages([]);
    setError(null);
    setShowSessions(false);
  };

  const send = async (text: string) => {
    const msg = text.trim();
    if (!msg || busy) return;
    setInput("");
    setError(null);
    setMessages((m) => [...m, { role: "user", text: msg }]);
    setBusy(true);
    try {
      const res = await agentApi.chat(msg, sessionId);
      setMode(res.mode);
      if (res.session_id !== sessionId) {
        setSessionId(res.session_id);
        localStorage.setItem(SESSION_KEY(persona), String(res.session_id));
        loadSessions();
      }
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: res.reply || (res.stop_reason === "refusal" ? "I can't help with that request." : ""),
          toolCalls: res.tool_calls,
          actions: res.pending_actions,
          mode: res.mode,
          stopReason: res.stop_reason,
        },
      ]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const updateAction = (updated: PendingAction) =>
    setMessages((ms) =>
      ms.map((m) => (m.actions ? { ...m, actions: m.actions.map((a) => (a.id === updated.id ? updated : a)) } : m)),
    );

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void send(input);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send(input);
    }
  };

  return (
    <div className="chat-wrap">
      <aside className={`chat-sessions ${showSessions ? "open" : ""}`} aria-label="Conversations">
        <button className="btn btn-primary btn-block" onClick={newChat}>
          + New conversation
        </button>
        <ul>
          {sessions.length === 0 && <li className="muted small">No conversations yet</li>}
          {sessions.map((s) => (
            <li key={s.id}>
              <button
                className={`session-item ${String(s.id) === String(sessionId) ? "active" : ""}`}
                onClick={() => void openSession(s.id)}
              >
                <span className="session-title">{s.title || `Conversation ${s.id}`}</span>
                {(s.updated_at || s.created_at) && <span className="small muted">{dateTime(s.updated_at || s.created_at)}</span>}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="chat-main" aria-label={title}>
        <div className="chat-head">
          <button className="btn btn-ghost btn-sm chat-sessions-toggle" onClick={() => setShowSessions((s) => !s)}>
            ☰ History
          </button>
          <h1>{title}</h1>
          {mode === "mock" && (
            <Badge tone="warn">
              <span title="No ANTHROPIC_API_KEY configured — responses come from a rule-based stub">mock mode</span>
            </Badge>
          )}
        </div>

        <div className="chat-log" aria-live="polite">
          {messages.length === 0 && !busy && (
            <div className="chat-empty">
              <p className="muted">Ask me anything. Try:</p>
              <div className="suggestions">
                {suggestions.map((s) => (
                  <button key={s} className="chip chip-button" onClick={() => void send(s)}>
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`bubble-row ${m.role}`}>
              <div className={`bubble ${m.role}`}>
                {m.role === "assistant" ? <Markdown text={m.text || "…"} /> : <p className="pre-wrap">{m.text}</p>}
                {m.toolCalls && m.toolCalls.length > 0 && (
                  <div className="tool-chips" aria-label="Tools used">
                    {m.toolCalls.map((t, j) => (
                      <span
                        key={j}
                        className={`chip ${t.is_error ? "chip-error" : ""}`}
                        title={JSON.stringify(t.input, null, 2)}
                      >
                        ⚙ {t.name}
                        {t.is_error ? " (error)" : ""}
                      </span>
                    ))}
                  </div>
                )}
                {m.actions?.map((a) => <ActionCard key={a.id} action={a} onChange={updateAction} onDone={send} />)}
              </div>
            </div>
          ))}
          {busy && (
            <div className="bubble-row assistant">
              <div className="bubble assistant typing" aria-label="Assistant is thinking">
                <span />
                <span />
                <span />
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        <ErrorBox error={error} />
        <form className="chat-input" onSubmit={onSubmit}>
          <label htmlFor={`chat-${persona}`} className="sr-only">
            Message
          </label>
          <textarea
            id={`chat-${persona}`}
            rows={2}
            maxLength={4000}
            placeholder="Type a message… (Enter to send, Shift+Enter for newline)"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={busy}
          />
          <button className="btn btn-primary" disabled={busy || !input.trim()}>
            Send
          </button>
        </form>
      </section>
    </div>
  );
}

function ActionCard({
  action,
  onChange,
  onDone,
}: {
  action: PendingAction;
  onChange: (a: PendingAction) => void;
  onDone: (msg: string) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const act = async (kind: "confirm" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      const updated = kind === "confirm" ? await agentApi.confirm(action.id) : await agentApi.reject(action.id);
      onChange(updated);
      // Let the agent know so it can follow up in context.
      void onDone(
        kind === "confirm"
          ? `[confirmed action ${action.id}]`
          : `[rejected action ${action.id}]`,
      );
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`action-card status-${action.status}`}>
      <div className="action-head">
        <strong>Action needs your confirmation</strong>
        <StatusBadge status={action.status} />
      </div>
      <p>{action.summary || label(action.tool_name)}</p>
      <details>
        <summary className="small">Details</summary>
        <pre className="code small">{JSON.stringify(action.input, null, 2)}</pre>
      </details>
      {action.status === "pending" ? (
        <div className="row gap">
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void act("confirm")}>
            Confirm
          </button>
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void act("reject")}>
            Reject
          </button>
        </div>
      ) : action.result !== null && action.result !== undefined ? (
        <details>
          <summary className="small">Result</summary>
          <pre className="code small">{typeof action.result === "string" ? action.result : JSON.stringify(action.result, null, 2)}</pre>
        </details>
      ) : null}
      <ErrorBox error={error} />
    </div>
  );
}