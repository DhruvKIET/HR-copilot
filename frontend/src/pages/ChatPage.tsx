import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  formatDate,
  roleLabel,
  type ChatResponse,
  type ConversationMessage,
  type ConversationSummary,
  type Trace,
} from "../api";
import { CitationCard, WebCitationCard } from "../components/CitationCard";
import { TraceDrawer } from "../components/TraceDrawer";
import {
  AlertIcon,
  ChatIcon,
  RefreshIcon,
  SendIcon,
  SparkIcon,
  ThumbDownIcon,
  ThumbUpIcon,
  TraceIcon,
  TrashIcon,
} from "../components/Icons";
import { CitedText, EmptyState, ScoreMeter, Skeleton, StatusBadge } from "../components/ui";
import { useAuth, useToast } from "../state";

interface Message {
  id: string;
  role: "user" | "assistant";
  text?: string;
  response?: ChatResponse;
  error?: string;
  feedback?: boolean | null;
}

const LAST_CONVERSATION_KEY = "hr-copilot.last-conversation";
const NEW_CHAT = "New chat";

function responseFromTrace(trace: Trace): ChatResponse {
  const score = trace.sufficiency_score;
  return {
    trace_id: trace.id,
    status: trace.status,
    answer: trace.answer,
    source: trace.source,
    query: trace.question,
    trace: trace.events,
    citations: trace.citations,
    web_citations: trace.web_citations,
    sufficiency: {
      score,
      label: score >= 0.7 ? "HIGH" : score >= 0.4 ? "MEDIUM" : "LOW",
      coverage: trace.coverage,
      confidence: trace.confidence,
      authority: trace.authority,
      contradiction_penalty: trace.contradiction_penalty,
      threshold: trace.threshold_used,
      explanation: trace.decision_reason,
      evidence_ids: trace.evidence.map((item) => item.chunk_id),
      missing_terms: [],
      contradiction: trace.contradiction_penalty > 0,
    },
    decision: {
      action: trace.decision,
      status: trace.status,
      reason: trace.decision_reason,
      requires_escalation: trace.decision === "escalate",
    },
    events: trace.events,
    timings: trace.timings,
    latency_ms: trace.latency_ms,
    escalation: null,
    warnings: [],
    clarification: null,
    topic_classification: trace.topic_classification,
    topic_confidence: trace.topic_confidence,
    topic_reason: trace.topic_reason,
    guardrail_action: trace.guardrail_action,
    security_flags: trace.security_flags,
    conversation_id: trace.conversation_id,
    message_id: trace.message_id,
    demo_notice: "",
  };
}

function responseFromMessage(message: ConversationMessage): ChatResponse {
  return {
    trace_id: message.trace_id ?? "",
    status: message.status,
    answer: message.content,
    source: message.source ?? "internal",
    query: "",
    trace: [],
    citations: message.citations,
    web_citations: message.web_citations,
    sufficiency: {
      score: 0,
      label: "LOW",
      coverage: 0,
      confidence: 0,
      authority: 0,
      contradiction_penalty: 0,
      threshold: 0,
      explanation: "Loaded from saved conversation.",
      evidence_ids: [],
      missing_terms: [],
      contradiction: false,
    },
    decision: {
      action: "answer",
      status: message.status,
      reason: "Loaded from saved conversation.",
      requires_escalation: false,
    },
    events: [],
    timings: {},
    latency_ms: 0,
    escalation: null,
    warnings: [],
    clarification: null,
    topic_classification: null,
    topic_confidence: null,
    topic_reason: null,
    guardrail_action: null,
    security_flags: [],
    conversation_id: message.conversation_id,
    message_id: message.id,
    demo_notice: "",
  };
}

const BASE_SAMPLES = [
  "How many paternity leave days am I entitled to? I'm based in Bangalore.",
  "How many annual leave days do I get in India?",
  "What is the meal limit in Bengaluru?",
  "How many casual leave days do I get?",
  "What is the garden leave policy?",
  "I want to report harassment by my manager.",
];

export function ChatPage() {
  const { user, health } = useAuth();
  const { notify } = useToast();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [traceId, setTraceId] = useState<string | null>(null);
  const [loadingConversation, setLoadingConversation] = useState(true);
  const [busyConversationId, setBusyConversationId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const samples =
    user?.role === "employee"
      ? BASE_SAMPLES
      : [...BASE_SAMPLES, "What is the compensation band for a Staff Engineer?"];

  const refreshConversations = useCallback(async () => {
    try {
      const result = await api.conversations();
      setConversations(result.conversations);
      return result.conversations;
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not load conversations.", "error");
      return [];
    }
  }, [notify]);

  const openConversation = useCallback(
    async (id: string) => {
      setLoadingConversation(true);
      try {
        const detail = await api.conversation(id);
        const ordered = [...detail.messages].sort((a, b) =>
          a.created_at.localeCompare(b.created_at),
        );
        const loaded: Message[] = [];
        for (const item of ordered) {
          if (item.role === "user") {
            loaded.push({ id: item.id, role: "user", text: item.content });
            continue;
          }
          let response: ChatResponse | null = null;
          if (item.trace_id) {
            try {
              response = responseFromTrace(await api.trace(item.trace_id));
            } catch {
              response = null;
            }
          }
          loaded.push({
            id: item.id,
            role: "assistant",
            response: response ?? responseFromMessage(item),
            feedback: null,
          });
        }
        setActiveId(id);
        setMessages(loaded);
        window.localStorage.setItem(LAST_CONVERSATION_KEY, id);
      } catch (error) {
        notify(error instanceof Error ? error.message : "Could not open this conversation.", "error");
      } finally {
        setLoadingConversation(false);
      }
    },
    [notify],
  );

  useEffect(() => {
    if (!user) {
      setMessages([]);
      setConversations([]);
      setLoadingConversation(false);
      return;
    }
    let cancelled = false;
    setLoadingConversation(true);
    api
      .conversations()
      .then((result) => {
        if (cancelled) return;
        setConversations(result.conversations);
        const saved = window.localStorage.getItem(LAST_CONVERSATION_KEY);
        const target =
          result.conversations.find((item) => item.id === saved)?.id ??
          result.conversations[0]?.id ??
          null;
        if (target) {
          void openConversation(target);
        } else {
          setActiveId(null);
          setMessages([]);
          setLoadingConversation(false);
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setLoadingConversation(false);
          notify(error instanceof Error ? error.message : "Could not load conversations.", "error");
        }
      });
    return () => {
      cancelled = true;
    };
    // openConversation/notify are stable; user id drives the reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  function startNewChat() {
    setActiveId(null);
    setMessages([]);
    setQuestion("");
    window.localStorage.removeItem(LAST_CONVERSATION_KEY);
  }

  async function ask(value: string) {
    const trimmed = value.trim();
    if (!trimmed || pending || loadingConversation || !user) return;
    setQuestion("");
    const questionId = crypto.randomUUID();
    setMessages((current) => [...current, { id: questionId, role: "user", text: trimmed }]);
    setPending(true);
    try {
      const response = await api.chat(trimmed, activeId);
      if (response.conversation_id) {
        setActiveId(response.conversation_id);
        window.localStorage.setItem(LAST_CONVERSATION_KEY, response.conversation_id);
      }
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          response,
          feedback: null,
        },
      ]);
      void refreshConversations();
    } catch (error) {
      const message = error instanceof Error ? error.message : "The copilot could not answer.";
      setMessages((current) => [
        ...current,
        { id: crypto.randomUUID(), role: "assistant", error: message },
      ]);
      notify(message, "error");
    } finally {
      setPending(false);
    }
  }

  async function rate(id: string, response: ChatResponse, helpful: boolean) {
    if (!user) return;
    try {
      await api.feedback(response.trace_id, helpful);
      setMessages((current) =>
        current.map((message) => (message.id === id ? { ...message, feedback: helpful } : message)),
      );
      notify(helpful ? "Thanks — feedback recorded." : "Thanks — we logged this answer for review.", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not save feedback.", "error");
    }
  }

  async function removeConversation(id: string) {
    if (busyConversationId) return;
    if (!window.confirm("Delete this conversation? The audit trace is retained.")) return;
    setBusyConversationId(id);
    try {
      await api.deleteConversation(id);
      setConversations((current) => current.filter((item) => item.id !== id));
      if (activeId === id) {
        startNewChat();
      }
      notify("Conversation deleted. Audit records are retained.", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not delete the conversation.", "error");
    } finally {
      setBusyConversationId(null);
    }
  }

  async function renameConversation(item: ConversationSummary) {
    const title = window.prompt("Conversation title", item.title);
    if (!title || title.trim() === item.title) return;
    try {
      const updated = await api.updateConversation(item.id, { title: title.trim() });
      setConversations((current) => current.map((row) => (row.id === updated.id ? updated : row)));
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not rename the conversation.", "error");
    }
  }

  const hasConversation = messages.length > 0 || pending;
  const activeTitle =
    conversations.find((item) => item.id === activeId)?.title ?? (activeId ? "Conversation" : NEW_CHAT);

  return (
    <div className="chat-page">
      <div className="chat-shell">
        <aside className="conversation-rail" aria-label="Conversation history">
          <button type="button" className="primary-button new-chat-button" onClick={startNewChat}>
            <SparkIcon size={16} /> New chat
          </button>
          <div className="rail-head">
            <span>History</span>
            <button
              type="button"
              className="icon-button"
              onClick={() => void refreshConversations()}
              aria-label="Refresh conversation history"
              title="Refresh history"
            >
              <RefreshIcon size={15} />
            </button>
          </div>
          <div className="rail-list">
            {conversations.length === 0 && (
              <p className="muted small rail-empty">No conversations yet. Ask a question to start one.</p>
            )}
            {conversations.map((item) => (
              <div
                key={item.id}
                className={`rail-item ${activeId === item.id ? "active" : ""}`}
              >
                <button
                  type="button"
                  className="rail-open"
                  onClick={() => void openConversation(item.id)}
                >
                  <span className="rail-title">{item.title}</span>
                  <span className="rail-preview">
                    {item.last_message_preview ?? `${item.message_count} messages`}
                  </span>
                  <span className="rail-meta">{formatDate(item.updated_at)}</span>
                </button>
                <div className="rail-actions">
                  <button
                    type="button"
                    className="icon-button"
                    onClick={() => void renameConversation(item)}
                    aria-label="Rename conversation"
                    title="Rename conversation"
                  >
                    ✎
                  </button>
                  <button
                    type="button"
                    className="icon-button danger"
                    onClick={() => void removeConversation(item.id)}
                    disabled={busyConversationId === item.id}
                    aria-label="Delete conversation"
                    title="Delete conversation"
                  >
                    <TrashIcon size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </aside>

        <section className="chat-main">
          <div className="chat-main-head">
            <div>
              <span className="eyebrow">
                <ChatIcon size={14} /> {activeTitle}
              </span>
              <h2>{hasConversation ? "Conversation" : "Grounded answers, not guesses."}</h2>
            </div>
            {activeId && <span className="pill pill-slate">{messages.length} messages</span>}
          </div>

          {!hasConversation && !loadingConversation && (
            <>
              <div className="capability-grid">
                <div className="capability">
                  <strong>Hybrid retrieval</strong>
                  <span>BM25 + dense vectors fused with reciprocal rank fusion.</span>
                </div>
                <div className="capability">
                  <strong>
                    {health?.threshold != null ? `${health.threshold.toFixed(2)} guardrail` : "Guardrail"}
                  </strong>
                  <span>Non-HR questions are refused before any retrieval or web call.</span>
                </div>
                <div className="capability">
                  <strong>Auditable</strong>
                  <span>Retrieval, scoring, decision and citations persist per answer.</span>
                </div>
              </div>
              <div className="samples">
                {samples.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="sample-chip"
                    onClick={() => ask(sample)}
                    disabled={pending || loadingConversation}
                  >
                    {sample}
                  </button>
                ))}
              </div>
              <EmptyState
                icon={<SparkIcon size={26} />}
                title={`Ask as ${user ? `${user.name} (${roleLabel[user.role]} · ${user.region})` : "a signed-in user"}`}
              >
                Try a policy question. Answers are scoped to your role and region by the authenticated account.
              </EmptyState>
            </>
          )}

          {loadingConversation && (
            <div className="answer-card">
              <Skeleton lines={5} />
            </div>
          )}

          <div className="conversation">
            {messages.map((message) =>
              message.role === "user" ? (
                <div key={message.id} className="message message-user">
                  <div className="bubble bubble-user">{message.text}</div>
                </div>
              ) : message.error ? (
                <div key={message.id} className="answer-card answer-error">
                  <div className="alert alert-error">
                    <AlertIcon size={16} /> {message.error}
                  </div>
                </div>
              ) : (
                <AnswerCard
                  key={message.id}
                  message={message}
                  onTrace={() => setTraceId(message.response?.trace_id ?? null)}
                  onFeedback={(helpful) => message.response && rate(message.id, message.response, helpful)}
                />
              ),
            )}

            {pending && (
              <div className="answer-card answer-pending">
                <div className="pending-row">
                  <span className="spinner" />
                  <span>Safety screen → HR topic guardrail → retrieval → sufficiency → answer…</span>
                </div>
                <Skeleton lines={3} />
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            className="composer"
            onSubmit={(event) => {
              event.preventDefault();
              ask(question);
            }}
          >
            <input
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Ask about leave, expenses, benefits, conduct, onboarding…"
              aria-label="Ask the HR Copilot"
              maxLength={2000}
              disabled={!user}
            />
            <button
              type="submit"
              className="primary-button"
              disabled={pending || loadingConversation || question.trim().length < 2}
            >
              <SendIcon size={17} />
              Ask
            </button>
          </form>
          <p className="composer-note">
            Responses are access-scoped, screened for secrets and prompt injection, cited, and audited. Not
            legal or HR advice.
          </p>
        </section>
      </div>

      <TraceDrawer traceId={traceId} onClose={() => setTraceId(null)} />
    </div>
  );
}

function AnswerCard({
  message,
  onTrace,
  onFeedback,
}: {
  message: Message;
  onTrace: () => void;
  onFeedback: (helpful: boolean) => void;
}) {
  const response = message.response;
  if (!response) return null;
  const { sufficiency, citations, web_citations, warnings } = response;

  return (
    <article className="answer-card">
      <header className="answer-head">
        <div className="answer-head-left">
          <StatusBadge status={response.status} />
          {response.source && <span className="pill pill-slate">{response.source}</span>}
          {response.escalation && <span className="pill pill-violet">{response.escalation.category}</span>}
          {response.decision.requires_escalation && !response.escalation && (
            <span className="pill pill-violet">escalated</span>
          )}
        </div>
        <div className="answer-head-right">
          <span className="muted small">{response.latency_ms} ms</span>
          {response.trace_id && (
            <button type="button" className="link-button" onClick={onTrace}>
              <TraceIcon size={15} /> View trace
            </button>
          )}
        </div>
      </header>

      <div className="answer-text">
        <CitedText text={response.answer} />
      </div>

      {response.clarification && <div className="alert alert-info">{response.clarification}</div>}

      {response.decision.reason && response.status !== "answered_internal" && (
        <div className="decision-note">
          <strong>Decision:</strong> {response.decision.reason}
        </div>
      )}

      {warnings.length > 0 && (
        <ul className="warning-list">
          {warnings.map((warning, index) => (
            <li key={index}>
              <AlertIcon size={14} /> {warning}
            </li>
          ))}
        </ul>
      )}

      {sufficiency.score > 0 && (
        <div className="answer-metrics">
          <ScoreMeter sufficiency={sufficiency} />
        </div>
      )}

      {citations.length > 0 && (
        <div className="citations">
          <div className="citations-title">Internal citations</div>
          {citations.map((citation) => (
            <CitationCard key={citation.chunk_id} citation={citation} compact />
          ))}
        </div>
      )}

      {web_citations.length > 0 && (
        <div className="citations">
          <div className="citations-title">Web sources (allow-listed)</div>
          {web_citations.map((citation) => (
            <WebCitationCard key={citation.url} citation={citation} />
          ))}
        </div>
      )}

      <footer className="answer-foot">
        <span className="muted small mono">trace {response.trace_id || "unavailable"}</span>
        <div className="feedback">
          <span className="muted small">Helpful?</span>
          <button
            type="button"
            className={`icon-button ${message.feedback === true ? "selected" : ""}`}
            onClick={() => onFeedback(true)}
            aria-label="Mark answer helpful"
            aria-pressed={message.feedback === true}
            disabled={!response.trace_id}
          >
            <ThumbUpIcon size={16} />
          </button>
          <button
            type="button"
            className={`icon-button ${message.feedback === false ? "selected" : ""}`}
            onClick={() => onFeedback(false)}
            aria-label="Mark answer not helpful"
            aria-pressed={message.feedback === false}
            disabled={!response.trace_id}
          >
            <ThumbDownIcon size={16} />
          </button>
        </div>
      </footer>
    </article>
  );
}
