import type { ReactNode } from "react";
import { pct, statusLabel, statusTone, type Sufficiency } from "../api";

export function StatusBadge({ status }: { status: string }) {
  const tone = statusTone(status);
  return (
    <span className={`badge badge-${tone}`}>
      <span className="badge-dot" />
      {statusLabel[status] ?? status.replaceAll("_", " ")}
    </span>
  );
}

export function Pill({ children, tone = "slate" }: { children: ReactNode; tone?: string }) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function ScoreMeter({
  sufficiency,
  compact = false,
}: {
  sufficiency: Sufficiency;
  compact?: boolean;
}) {
  const tone = sufficiency.label === "HIGH" ? "green" : sufficiency.label === "MEDIUM" ? "amber" : "red";
  return (
    <div className={`score-meter ${compact ? "score-meter-compact" : ""}`}>
      <div className="score-meter-head">
        <span className="score-value">{sufficiency.score.toFixed(2)}</span>
        <span className={`score-label score-${tone}`}>{sufficiency.label}</span>
        {!compact && <span className="muted small">threshold {sufficiency.threshold.toFixed(2)}</span>}
      </div>
      <div className="score-track" role="meter" aria-valuenow={sufficiency.score} aria-valuemin={0} aria-valuemax={1}>
        <div className={`score-fill fill-${tone}`} style={{ width: pct(sufficiency.score) }} />
        <div className="score-threshold" style={{ left: pct(sufficiency.threshold) }} title={`Threshold ${sufficiency.threshold}`} />
      </div>
      {!compact && (
        <div className="score-breakdown">
          <span>Coverage {pct(sufficiency.coverage)}</span>
          <span>Confidence {pct(sufficiency.confidence)}</span>
          <span>Authority {pct(sufficiency.authority)}</span>
          {sufficiency.contradiction && <span className="danger-text">Contradiction</span>}
        </div>
      )}
    </div>
  );
}

/** Renders answer text and visually highlights inline [n] citation markers. */
export function CitedText({ text }: { text: string }) {
  const paragraphs = text.split(/\n+/).filter(Boolean);
  return (
    <>
      {paragraphs.map((paragraph, index) => {
        const parts = paragraph.split(/(\[\d+\])/g);
        return (
          <p key={index}>
            {parts.map((part, partIndex) =>
              /^\[\d+\]$/.test(part) ? (
                <sup key={partIndex} className="cite-marker">
                  {part}
                </sup>
              ) : (
                <span key={partIndex}>{part}</span>
              ),
            )}
          </p>
        );
      })}
    </>
  );
}

export function Skeleton({ lines = 3, className = "" }: { lines?: number; className?: string }) {
  return (
    <div className={`skeleton ${className}`} aria-hidden="true">
      {Array.from({ length: lines }).map((_, index) => (
        <div
          key={index}
          className="skeleton-line"
          style={{ width: `${88 - (index % 3) * 18}%` }}
        />
      ))}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty-state">
      {icon && <div className="empty-icon">{icon}</div>}
      <h3>{title}</h3>
      {children && <div className="empty-body">{children}</div>}
    </div>
  );
}

export function Spinner({ size = 18 }: { size?: number }) {
  return <span className="spinner" style={{ width: size, height: size }} aria-label="Loading" />;
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}
