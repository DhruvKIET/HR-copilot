import { useEffect, useRef, useState } from "react";
import { api, roleLabel, type ChatResponse, type Trace } from "../api";
import { CitationCard, WebCitationCard } from "../components/CitationCard";
import { TraceDrawer } from "../components/TraceDrawer";
import { AlertIcon, SendIcon, SparkIcon, ThumbDownIcon, ThumbUpIcon, TraceIcon, TrashIcon } from "../components/Icons";
import { CitedText, EmptyState, ScoreMeter, Skeleton, StatusBadge } from "../components/ui";
import { useDemo, useToast } from "../state";

interface Message {
  id: string;
  role: "user" | "assistant";
  text?: string;
  response?: ChatResponse;
  error?: string;
  feedback?: boolean | null;
  showTrace?: boolean;
  historyId?: string;
}

function responseFromTrace(trace: Trace): ChatResponse {
  const score = trace.sufficiency_score;
  return {
    trace_id: trace.id,
    status: trace.status,
    answer: trace.answer,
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
  const { user, health } = useDemo();
  const { notify } = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [traceId, setTraceId] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [deletingHistoryId, setDeletingHistoryId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const samples =
    user?.role === "employee"
      ? BASE_SAMPLES
      : [...BASE_SAMPLES, "What is the compensation band for a Staff Engineer?"];

  useEffect(() => {
    if (!user) {
      setMessages([]);
      setHistoryLoading(false);
      return;
    }
    let cancelled = false;
    setMessages([]);
    setHistoryLoading(true);
    api.chatHistory(user.id)
      .then((history) => {
        if (cancelled) return;
        setMessages(history.flatMap((trace) => {
          const response = responseFromTrace(trace);
          return [
            {
              id: `${trace.id}:question`,
              role: "user" as const,
              text: trace.question,
              historyId: trace.id,
            },
            {
              id: `${trace.id}:answer`,
              role: "assistant" as const,
              response,
              feedback: trace.feedback_helpful,
              historyId: trace.id,
            },
          ];
        }));
      })
      .catch((error) => {
        if (!cancelled) notify(error instanceof Error ? error.message : "Could not load chat history.", "error");
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user?.id, notify]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  async function ask(value: string) {
    const trimmed = value.trim();
    if (!trimmed || pending || historyLoading || !user) return;
    setQuestion("");
    const questionId = crypto.randomUUID();
    setMessages((current) => [...current, { id: questionId, role: "user", text: trimmed }]);
    setPending(true);
    try {
      const response = await api.chat(user.id, trimmed);
      setMessages((current) => [
        ...current.map((message) => message.id === questionId ? { ...message, historyId: response.trace_id } : message),
        { id: crypto.randomUUID(), role: "assistant", response, feedback: null, historyId: response.trace_id },
      ]);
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
      await api.feedback(user.id, response.trace_id, helpful);
      setMessages((current) =>
        current.map((message) => (message.id === id ? { ...message, feedback: helpful } : message)),
      );
      notify(helpful ? "Thanks — feedback recorded." : "Thanks — we logged this answer for review.", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not save feedback.", "error");
    }
  }

  async function deleteHistory(traceIdToHide: string) {
    if (!user || deletingHistoryId) return;
    setDeletingHistoryId(traceIdToHide);
    try {
      await api.hideChatHistory(user.id, traceIdToHide);
      setMessages((current) => current.filter((message) => message.historyId !== traceIdToHide));
      notify("Removed from chat history. Audit records are retained.", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not remove chat history.", "error");
    } finally {
      setDeletingHistoryId(null);
    }
  }

  const hasConversation = messages.length > 0 || pending;

  return (
    <div className="chat-page">
      <section className={`chat-hero ${hasConversation ? "chat-hero-compact" : ""}`}>
        <div>
          <span className="eyebrow">
            <SparkIcon size={14} /> Agentic retrieval · sufficiency gate · citations
          </span>
          <h2>Grounded answers, not guesses.</h2>
          <p>
            The copilot searches only documents permitted for your role within India, scores whether the
            evidence is sufficient, and refuses to answer below the guardrail. Every step is traced.
          </p>
        </div>
        {!hasConversation && !historyLoading && (
          <div className="capability-grid">
            <div className="capability">
              <strong>Hybrid retrieval</strong>
              <span>BM25 + dense vectors fused with reciprocal rank fusion.</span>
            </div>
            <div className="capability">
              <strong>
                {health?.threshold != null ? `${health.threshold.toFixed(2)} guardrail` : "Guardrail"}
              </strong>
              <span>Below-threshold questions escalate instead of hallucinating.</span>
            </div>
            <div className="capability">
              <strong>Auditable</strong>
              <span>Retrieval, scoring, decision and citations persist per answer.</span>
            </div>
          </div>
        )}
        {!hasConversation && historyLoading && <div className="panel"><Skeleton lines={4} /></div>}
      </section>

      <div className="samples">
        {samples.slice(0, hasConversation ? 4 : samples.length).map((sample) => (
          <button key={sample} type="button" className="sample-chip" onClick={() => ask(sample)} disabled={pending || historyLoading}>
            {sample}
          </button>
        ))}
      </div>

      {!hasConversation && (
        <EmptyState
          icon={<SparkIcon size={26} />}
          title={`Ask as ${user ? `${user.name} (${roleLabel[user.role]} · ${user.region})` : "a demo user"}`}
        >
          Try a policy question. Use the identity picker to switch roles; policy answers remain scoped to India.
        </EmptyState>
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
              onDelete={() => message.historyId && deleteHistory(message.historyId)}
              deleting={message.historyId === deletingHistoryId}
            />
          ),
        )}

        {pending && (
          <div className="answer-card answer-pending">
            <div className="pending-row">
              <span className="spinner" />
              <span>Retrieving authorized passages → scoring sufficiency → applying the guardrail…</span>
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
        <button type="submit" className="primary-button" disabled={pending || historyLoading || question.trim().length < 2}>
          <SendIcon size={17} />
          Ask
        </button>
      </form>
      <p className="composer-note">
        Demo identity resolved server-side. Answers cite synthetic policy documents only — not legal or HR advice.
      </p>

      <TraceDrawer traceId={traceId} onClose={() => setTraceId(null)} />
    </div>
  );
}

function AnswerCard({
  message,
  onTrace,
  onFeedback,
  onDelete,
  deleting,
}: {
  message: Message;
  onTrace: () => void;
  onFeedback: (helpful: boolean) => void;
  onDelete: () => void;
  deleting: boolean;
}) {
  const response = message.response;
  if (!response) return null;
  const { sufficiency, citations, web_citations, warnings } = response;

  return (
    <article className="answer-card">
      <header className="answer-head">
        <div className="answer-head-left">
          <StatusBadge status={response.status} />
          {response.escalation && <span className="pill pill-violet">{response.escalation.category}</span>}
          {response.decision.requires_escalation && !response.escalation && (
            <span className="pill pill-violet">escalated</span>
          )}
        </div>
        <div className="answer-head-right">
          <span className="muted small">{response.latency_ms} ms</span>
          <button type="button" className="link-button" onClick={onTrace}>
            <TraceIcon size={15} /> View trace
          </button>
          {message.historyId && (
            <button type="button" className="icon-button danger" onClick={onDelete} disabled={deleting} aria-label="Remove from chat history" title="Remove from chat history">
              <TrashIcon size={16} />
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

      <div className="answer-metrics">
        <ScoreMeter sufficiency={sufficiency} />
      </div>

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
        <span className="muted small mono">trace {response.trace_id}</span>
        <div className="feedback">
          <span className="muted small">Helpful?</span>
          <button
            type="button"
            className={`icon-button ${message.feedback === true ? "selected" : ""}`}
            onClick={() => onFeedback(true)}
            aria-label="Mark answer helpful"
            aria-pressed={message.feedback === true}
          >
            <ThumbUpIcon size={16} />
          </button>
          <button
            type="button"
            className={`icon-button ${message.feedback === false ? "selected" : ""}`}
            onClick={() => onFeedback(false)}
            aria-label="Mark answer not helpful"
            aria-pressed={message.feedback === false}
          >
            <ThumbDownIcon size={16} />
          </button>
        </div>
      </footer>
    </article>
  );
}
