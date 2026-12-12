import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  api,
  formatDay,
  roleLabel,
  type DocumentRecord,
  type Region,
  type Role,
} from "../api";
import { DocsIcon, RefreshIcon, SearchIcon, TrashIcon, UploadIcon } from "../components/Icons";
import { EmptyState, Field, Skeleton } from "../components/ui";
import { useDemo, useToast } from "../state";

const REGIONS: Region[] = ["IN", "GLOBAL"];

export function DocumentsPage() {
  const { user, refreshHealth } = useDemo();
  const { notify } = useToast();
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showUpload, setShowUpload] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const isHr = user?.role === "hr_admin";

  async function load() {
    if (!user) return;
    setLoading(true);
    try {
      setDocuments(await api.documents(user.id));
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not load documents.", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return documents;
    return documents.filter((doc) =>
      `${doc.title} ${doc.filename} ${doc.region} ${doc.access_role}`.toLowerCase().includes(needle),
    );
  }, [documents, query]);

  async function act(id: string, action: () => Promise<unknown>, success: string): Promise<boolean> {
    setBusyId(id);
    try {
      await action();
      notify(success, "success");
      await load();
      await refreshHealth();
      return true;
    } catch (error) {
      notify(error instanceof Error ? error.message : "Action failed.", "error");
      return false;
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="page">
      <section className="page-intro">
        <div>
          <p>
            {isHr
              ? "Create, review, edit, re-index and retire India or global policy documents."
              : "These are the active documents your role and region can retrieve from. Restricted documents are omitted entirely."}
          </p>
        </div>
        {isHr && (
          <button type="button" className="primary-button" onClick={() => setShowUpload((open) => !open)}>
            <UploadIcon size={17} />
            {showUpload ? "Close upload" : "Upload document"}
          </button>
        )}
      </section>

      {showUpload && isHr && user && (
        <UploadPanel
          employeeId={user.id}
          onDone={async () => {
            setShowUpload(false);
            await load();
            await refreshHealth();
          }}
        />
      )}

      <div className="toolbar">
        <div className="search-box">
          <SearchIcon size={16} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Filter by title, region, access role…"
            aria-label="Filter documents"
          />
        </div>
        <div className="toolbar-meta">
          <span className="pill pill-slate">{documents.length} visible</span>
          <span className="pill pill-green">{documents.filter((doc) => doc.status === "active").length} active</span>
          <span className="pill pill-teal">{documents.filter((doc) => doc.is_synthetic).length} synthetic</span>
        </div>
      </div>

      {loading ? (
        <div className="panel">
          <Skeleton lines={6} />
        </div>
      ) : filtered.length === 0 ? (
        <EmptyState icon={<DocsIcon size={26} />} title="No documents match">
          Clear the filter or upload a policy as an HR admin.
        </EmptyState>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Document</th>
                <th>Region</th>
                <th>Access</th>
                <th>Version</th>
                <th>Status</th>
                <th>Chunks</th>
                <th>Effective</th>
                {isHr && <th className="right">Actions</th>}
              </tr>
            </thead>
            <tbody>
              {filtered.map((doc) => (
                <Fragment key={doc.id}>
                <tr key={doc.id} className={busyId === doc.id ? "row-busy" : ""}>
                  <td>
                    <div className="doc-title">{doc.title}</div>
                    <div className="muted small">
                      {doc.filename} · {doc.doc_type}
                      {doc.is_synthetic && <span className="pill pill-teal tiny">synthetic</span>}
                    </div>
                  </td>
                  <td>
                    <span className="pill pill-slate">{doc.region}</span>
                  </td>
                  <td>{roleLabel[doc.access_role as Role] ?? doc.access_role}</td>
                  <td>v{doc.version}</td>
                  <td>
                    <span className={`pill ${doc.status === "active" ? "pill-green" : "pill-amber"}`}>{doc.status}</span>
                  </td>
                  <td>{doc.chunk_count}</td>
                  <td>{formatDay(doc.effective_date)}</td>
                  {isHr && (
                    <td className="right">
                      <div className="row-actions">
                        <button
                          type="button"
                          className="small-button"
                          disabled={busyId === doc.id}
                          onClick={() => setEditingId((current) => current === doc.id ? null : doc.id)}
                        >
                          {editingId === doc.id ? "Close edit" : "Edit"}
                        </button>
                        <button
                          type="button"
                          className="icon-button"
                          title="Re-index embeddings"
                          disabled={busyId === doc.id}
                          onClick={() =>
                            act(doc.id, () => api.reindexDocument(user!.id, doc.id), `Re-indexed “${doc.title}”.`)
                          }
                        >
                          <RefreshIcon size={16} />
                        </button>
                        <button
                          type="button"
                          className="small-button"
                          disabled={busyId === doc.id}
                          onClick={() =>
                            act(
                              doc.id,
                              () =>
                                api.updateDocument(user!.id, doc.id, {
                                  status: doc.status === "active" ? "inactive" : "active",
                                }),
                              doc.status === "active" ? `Deactivated “${doc.title}”.` : `Activated “${doc.title}”.`,
                            )
                          }
                        >
                          {doc.status === "active" ? "Deactivate" : "Activate"}
                        </button>
                        <button
                          type="button"
                          className="icon-button danger"
                          title="Delete document"
                          disabled={busyId === doc.id}
                          onClick={() => {
                            if (window.confirm(`Delete “${doc.title}” and its chunks? This cannot be undone.`)) {
                              act(doc.id, () => api.deleteDocument(user!.id, doc.id), `Deleted “${doc.title}”.`);
                            }
                          }}
                        >
                          <TrashIcon size={16} />
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
                {isHr && editingId === doc.id && (
              <tr key={`${doc.id}-edit`}>
                <td colSpan={8}>
                  <DocumentEditForm
                    document={doc}
                    onCancel={() => setEditingId(null)}
                    onSave={async (patch) => {
                      const saved = await act(
                        doc.id,
                        () => api.updateDocument(user!.id, doc.id, patch),
                        `Updated “${doc.title}”.`,
                      );
                      if (saved) setEditingId(null);
                    }}
                  />
                </td>
              </tr>
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function DocumentEditForm({
  document,
  onCancel,
  onSave,
}: {
  document: DocumentRecord;
  onCancel: () => void;
  onSave: (patch: Partial<Pick<DocumentRecord, "title" | "version" | "effective_date" | "region" | "access_role" | "status">>) => Promise<void>;
}) {
  const [title, setTitle] = useState(document.title);
  const [version, setVersion] = useState(document.version);
  const [effectiveDate, setEffectiveDate] = useState(document.effective_date ?? "");
  const [region, setRegion] = useState<Region>(document.region as Region);
  const [accessRole, setAccessRole] = useState<Role>(document.access_role as Role);
  const [status, setStatus] = useState<DocumentRecord["status"]>(document.status);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await onSave({
        title: title.trim(),
        version: version.trim(),
        effective_date: effectiveDate || null,
        region,
        access_role: accessRole,
        status,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel document-edit-form" onSubmit={submit}>
      <h3 className="panel-title">Edit document metadata</h3>
      <div className="form-grid">
        <Field label="Title"><input value={title} required minLength={2} maxLength={240} onChange={(event) => setTitle(event.target.value)} /></Field>
        <Field label="Version"><input value={version} required maxLength={24} onChange={(event) => setVersion(event.target.value)} /></Field>
        <Field label="Region">
          <select value={region} onChange={(event) => setRegion(event.target.value as Region)}>
            {REGIONS.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </Field>
        <Field label="Minimum access role">
          <select value={accessRole} onChange={(event) => setAccessRole(event.target.value as Role)}>
            <option value="employee">Employee</option>
            <option value="manager">Manager</option>
            <option value="hr_admin">HR Admin</option>
          </select>
        </Field>
        <Field label="Effective date" hint="Leave blank for always effective">
          <input type="date" value={effectiveDate} onChange={(event) => setEffectiveDate(event.target.value)} />
        </Field>
        <Field label="Status">
          <select value={status} onChange={(event) => setStatus(event.target.value as DocumentRecord["status"])}>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </Field>
      </div>
      <div className="form-actions">
        <button type="submit" className="primary-button" disabled={busy || title.trim().length < 2 || !version.trim()}>
          {busy ? "Saving…" : "Save changes"}
        </button>
        <button type="button" className="small-button" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function UploadPanel({ employeeId, onDone }: { employeeId: string; onDone: () => Promise<void> }) {
  const { notify } = useToast();
  const [title, setTitle] = useState("");
  const [region, setRegion] = useState<Region>("IN");
  const [accessRole, setAccessRole] = useState<Role>("employee");
  const [version, setVersion] = useState("1.0");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const canSubmit = Boolean(title.trim() && file && !busy);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || !canSubmit) return;
    const form = new FormData();
    form.set("file", file);
    form.set("title", title.trim());
    form.set("region", region);
    form.set("access_role", accessRole);
    form.set("version", version);
    if (effectiveDate) form.set("effective_date", effectiveDate);

    setBusy(true);
    try {
      const doc = await api.uploadDocument(employeeId, form);
      notify(`Uploaded “${doc.title}” (${doc.chunk_count} chunks).`, "success");
      setTitle("");
      setFile(null);
      setEffectiveDate("");
      if (fileRef.current) fileRef.current.value = "";
      await onDone();
    } catch (error) {
      notify(error instanceof Error ? error.message : "Upload failed.", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel upload-panel" onSubmit={submit}>
      <h3 className="panel-title">Upload a policy (Markdown or plain text)</h3>
      <div className="form-grid">
        <Field label="Title">
          <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. UK Leave Policy" />
        </Field>
        <Field label="File" hint="Allowed: .md, .markdown, .txt, .pdf, .docx · max 8 MB">
          <input
            ref={fileRef}
            type="file"
            accept=".md,.markdown,.txt,.pdf,.docx,text/markdown,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </Field>
        <Field label="Region">
          <select value={region} onChange={(event) => setRegion(event.target.value as Region)}>
            {REGIONS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Minimum access role">
          <select value={accessRole} onChange={(event) => setAccessRole(event.target.value as Role)}>
            <option value="employee">Employee</option>
            <option value="manager">Manager</option>
            <option value="hr_admin">HR Admin</option>
          </select>
        </Field>
        <Field label="Version">
          <input value={version} onChange={(event) => setVersion(event.target.value)} />
        </Field>
        <Field label="Effective date" hint="Leave blank for always effective">
          <input type="date" value={effectiveDate} onChange={(event) => setEffectiveDate(event.target.value)} />
        </Field>
      </div>
      <div className="form-actions">
        <button type="submit" className="primary-button" disabled={!canSubmit}>
          {busy ? "Uploading…" : "Upload & index"}
        </button>
      </div>
    </form>
  );
}
