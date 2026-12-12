import type { Citation, WebCitation } from "../api";
import { formatDay } from "../api";

export function CitationCard({ citation, compact = false }: { citation: Citation; compact?: boolean }) {
  return (
    <div className={`citation-card ${compact ? "citation-compact" : ""}`}>
      <span className="citation-index">[{citation.id}]</span>
      <div className="citation-body">
        <div className="citation-head">
          <strong>{citation.title}</strong>
          {citation.section && <span className="citation-section">§ {citation.section}</span>}
        </div>
        {!compact && <p className="citation-snippet">{citation.snippet}</p>}
        <div className="citation-meta">
          <span className="pill pill-slate">{citation.region}</span>
          <span>v{citation.version}</span>
          {citation.effective_date && <span>effective {formatDay(citation.effective_date)}</span>}
          {citation.page != null && <span>p.{citation.page}</span>}
        </div>
      </div>
    </div>
  );
}

export function WebCitationCard({ citation }: { citation: WebCitation }) {
  return (
    <a className="citation-card citation-web" href={citation.url} target="_blank" rel="noreferrer noopener">
      <span className="citation-index">[{citation.id}]</span>
      <div className="citation-body">
        <div className="citation-head">
          <strong>{citation.title}</strong>
          <span className="citation-section">{citation.domain}</span>
        </div>
        <p className="citation-snippet">{citation.snippet}</p>
        <div className="citation-meta">
          <span className="pill pill-teal">web</span>
          <span>{citation.url}</span>
        </div>
      </div>
    </a>
  );
}
