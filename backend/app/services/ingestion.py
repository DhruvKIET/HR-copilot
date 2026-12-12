from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from ..core.config import UPLOAD_DIR
from ..models import Chunk, Document, utcnow
from .embeddings import get_embedder
from .redaction import redact
from .safety import looks_like_injection
from .text_utils import token_count

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}
MAX_CHUNK_CHARS = 780
CHUNK_OVERLAP_CHARS = 140


class IngestionError(Exception):
    """Raised when a file cannot be ingested; message is safe to show to admins."""


@dataclass
class TextBlock:
    text: str
    section: str | None = None
    page: int | None = None


@dataclass
class ChunkDraft:
    text: str
    section: str | None
    page: int | None


_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]?\s+([A-Z][^\n]{2,80})$")


def _split_paragraphs(text: str) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return [re.sub(r"[ \t]+", " ", p) for p in paragraphs]


def _blocks_from_markdown(text: str) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    section: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            blocks.append(TextBlock("\n\n".join(buffer).strip(), section))
            buffer.clear()

    for line in text.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            flush()
            section = heading.group(2).strip()
            continue
        if not line.strip():
            if buffer:
                blocks.append(TextBlock("\n\n".join(buffer).strip(), section))
                buffer.clear()
            continue
        buffer.append(line.rstrip())
    flush()
    return [b for b in blocks if b.text]


def _blocks_from_plain_text(text: str) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    section: str | None = None
    for paragraph in _split_paragraphs(text):
        match = _NUMBERED_HEADING_RE.match(paragraph)
        if match:
            section = paragraph.strip()[:120]
        blocks.append(TextBlock(paragraph, section))
    return blocks


def _extract_txt_or_md(path: Path, doc_type: str) -> list[TextBlock]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1")
    if doc_type in {"md", "markdown"} or "#" in text[:2000]:
        return _blocks_from_markdown(text)
    return _blocks_from_plain_text(text)


def _extract_pdf(path: Path) -> list[TextBlock]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise IngestionError("pypdf is required to ingest PDF files.") from exc

    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001
        raise IngestionError(f"Could not read PDF: {str(exc)[:200]}") from exc

    blocks: list[TextBlock] = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - one bad page must not kill the document
            continue
        section: str | None = None
        for paragraph in _split_paragraphs(text):
            blocks.append(TextBlock(paragraph, section, page_number))
            if section is None and len(paragraph) < 90 and paragraph.upper() == paragraph:
                section = paragraph.strip()
    if not any(block.text.strip() for block in blocks):
        raise IngestionError("The PDF contains no extractable text (it may be scanned). OCR is not included.")
    return blocks


def _extract_docx(path: Path) -> list[TextBlock]:
    try:
        import docx  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise IngestionError("python-docx is required to ingest DOCX files.") from exc

    try:
        document = docx.Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise IngestionError(f"Could not read DOCX: {str(exc)[:200]}") from exc

    blocks: list[TextBlock] = []
    section: str | None = None
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name or "") if paragraph.style is not None else ""
        if style.startswith("Heading") or style == "Title":
            section = text[:120]
            continue
        blocks.append(TextBlock(text, section))
    return blocks


def extract_blocks(path: Path, doc_type: str) -> list[TextBlock]:
    if doc_type == "pdf":
        return _extract_pdf(path)
    if doc_type == "docx":
        return _extract_docx(path)
    if doc_type in {"txt", "md", "markdown"}:
        return _extract_txt_or_md(path, doc_type)
    raise IngestionError(f"Unsupported document type '{doc_type}'.")


def _split_long_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(current) + len(sentence) + 1 <= limit:
            current = (current + " " + sentence).strip()
        else:
            if current:
                pieces.append(current)
            current = sentence.strip()
    if current:
        pieces.append(current)
    return pieces


def pack_chunks(blocks: list[TextBlock]) -> list[ChunkDraft]:
    chunks: list[ChunkDraft] = []
    buffer = ""
    section: str | None = None
    page: int | None = None

    def flush() -> None:
        nonlocal buffer
        if buffer.strip():
            for piece in _split_long_text(buffer.strip()):
                chunks.append(ChunkDraft(piece, section, page))
        buffer = ""

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if buffer and (block.section != section or block.page != page):
            flush()
        if not buffer:
            section, page = block.section, block.page
            buffer = text
            continue
        if len(buffer) + len(text) + 2 <= MAX_CHUNK_CHARS:
            buffer += "\n\n" + text
        else:
            tail = buffer[-CHUNK_OVERLAP_CHARS:]
            tail = tail[tail.find(" ") + 1 :] if " " in tail else tail
            flush()
            section, page = block.section, block.page
            buffer = (tail + "\n\n" + text).strip() if tail else text

    flush()
    return [chunk for chunk in chunks if chunk.text.strip()]


def _document_type(filename: str) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise IngestionError(
            f"Unsupported file type '{extension or 'unknown'}'. Allowed: PDF, DOCX, TXT, MD."
        )
    return "markdown" if extension == ".markdown" else extension.lstrip(".")


def _rows_for_document(
    document_id: str, drafts: list[ChunkDraft], *, redact_pii: bool
) -> tuple[list[Chunk], dict[str, int], str]:
    embedder = get_embedder()
    texts: list[str] = []
    redaction_counts: dict[str, int] = {}
    for draft in drafts:
        text = draft.text
        if redact_pii:
            outcome = redact(text)
            text = outcome.text
            for label, count in outcome.counts.items():
                redaction_counts[label] = redaction_counts.get(label, 0) + count
        texts.append(text)

    vectors = embedder.embed_documents(texts)
    chunks: list[Chunk] = []
    for index, (draft, text) in enumerate(zip(drafts, texts)):
        vector = vectors[index].astype("float32")
        chunks.append(
            Chunk(
                id=f"{document_id}-{index:04d}",
                document_id=document_id,
                chunk_index=index,
                section=(draft.section or None),
                page=draft.page,
                text=text,
                embedding=vector.tobytes(),
                token_count=token_count(text),
                injection_flag=looks_like_injection(text),
            )
        )
    return chunks, redaction_counts, embedder.name


def ingest_document(
    db: Session,
    *,
    path: Path,
    filename: str,
    title: str,
    region: str,
    access_role: str,
    version: str,
    effective_date: date | None,
    is_synthetic: bool = False,
    source_note: str = "",
    pii_redaction: bool = True,
) -> Document:
    doc_type = _document_type(filename)
    blocks = extract_blocks(path, doc_type)
    drafts = pack_chunks(blocks)
    if not drafts:
        raise IngestionError("No text could be extracted from this document.")

    document_id = str(uuid.uuid4())
    chunks, redaction_counts, embedding_name = _rows_for_document(
        document_id, drafts, redact_pii=pii_redaction
    )

    document = Document(
        id=document_id,
        title=title.strip() or Path(filename).stem,
        filename=filename,
        stored_path=str(path),
        doc_type=doc_type,
        region=region,
        access_role=access_role,
        version=version,
        effective_date=effective_date,
        status="active",
        is_synthetic=is_synthetic,
        source_note=source_note,
        size_bytes=path.stat().st_size if path.exists() else 0,
        chunk_count=len(chunks),
        embedding_model=embedding_name,
        error=None,
    )
    document.chunks = chunks
    if redaction_counts:
        summary = ", ".join(f"{label}×{count}" for label, count in sorted(redaction_counts.items()))
        document.source_note = (document.source_note + f" PII redacted at ingest: {summary}.").strip()
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def reindex_document(db: Session, document: Document, *, pii_redaction: bool = True) -> Document:
    path = Path(document.stored_path)
    if not path.exists():
        raise IngestionError("The original file for this document is missing; upload it again.")
    blocks = extract_blocks(path, document.doc_type)
    drafts = pack_chunks(blocks)
    if not drafts:
        raise IngestionError("No text could be extracted during reindexing.")

    for chunk in list(document.chunks):
        db.delete(chunk)
    db.flush()

    chunks, _, embedding_name = _rows_for_document(document.id, drafts, redact_pii=pii_redaction)
    for chunk in chunks:
        db.add(chunk)
    document.chunk_count = len(chunks)
    document.embedding_model = embedding_name
    document.error = None
    document.updated_at = utcnow()
    db.commit()
    db.refresh(document)
    return document


def delete_document(db: Session, document: Document) -> None:
    stored = Path(document.stored_path)
    db.delete(document)
    db.commit()
    try:
        if stored.exists() and UPLOAD_DIR in stored.parents:
            stored.unlink()
    except OSError:
        pass


def save_upload(data: bytes, filename: str, max_mb: float) -> Path:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise IngestionError(
            f"Unsupported file type '{extension or 'unknown'}'. Allowed: PDF, DOCX, TXT, MD."
        )
    if len(data) == 0:
        raise IngestionError("The uploaded file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise IngestionError(f"File is larger than the {max_mb:g} MB limit.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)
    target = UPLOAD_DIR / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    target.write_bytes(data)
    return target
