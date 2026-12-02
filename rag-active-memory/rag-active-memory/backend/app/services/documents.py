"""Document ingestion: validate, store, extract, chunk, embed, index, and delete everywhere."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import session_factory
from app.models import Document, new_id, utcnow
from app.security import safe_child_path, sanitise_filename
from app.services import settings_service
from app.services.chunking import build_chunk_metadata, chunk_document
from app.services.extraction import ExtractionError, detect_content_type, extract_text, validate_content
from app.state import AppState

logger = logging.getLogger(__name__)


class UploadRejected(ValueError):
    pass


def store_upload(db: Session, state: AppState, owner_id: str, filename: str, data: bytes) -> Document:
    clean_name = sanitise_filename(filename)
    try:
        content_type = detect_content_type(clean_name)
    except ExtractionError as exc:
        raise UploadRejected(str(exc)) from exc
    if len(data) > state.env.max_upload_bytes:
        raise UploadRejected(f"File is larger than the {state.env.max_upload_size_mb} MB limit.")
    try:
        validate_content(data, content_type)
    except ExtractionError as exc:
        raise UploadRejected(str(exc)) from exc

    doc_id = new_id()
    stored_name = f"{doc_id}.{content_type}"  # never reuse the user's filename on disk
    upload_dir = state.env.upload_path
    upload_dir.mkdir(parents=True, exist_ok=True)
    path = safe_child_path(upload_dir, stored_name)
    path.write_bytes(data)

    doc = Document(
        id=doc_id,
        owner_id=owner_id,
        filename=clean_name,
        stored_name=stored_name,
        content_type=content_type,
        size_bytes=len(data),
        status="pending",
    )
    db.add(doc)
    db.commit()
    return doc


def file_path(state: AppState, doc: Document) -> Path:
    return safe_child_path(state.env.upload_path, doc.stored_name)


def index_document(state: AppState, document_id: str) -> None:
    """Extract, chunk, embed and index one document. Safe to run in a background task.

    Any failure leaves the document in status 'failed' with its partial vectors removed,
    so the database and vector store never disagree.
    """
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        doc.status = "processing"
        doc.error = None
        db.commit()
        runtime = settings_service.load(db, state.env)
        try:
            data = file_path(state, doc).read_bytes()
            extracted = extract_text(data, doc.content_type)
            chunks = chunk_document(extracted, runtime.chunk_size, runtime.chunk_overlap)
            if not chunks:
                raise ExtractionError("No text chunks could be produced from this document.")
            texts = [c.text for c in chunks]
            embeddings = state.embedder.embed_documents(texts)
            ts = int(doc.uploaded_at.timestamp())
            metadatas = [
                build_chunk_metadata(
                    c, document_id=doc.id, document_name=doc.filename, content_type=doc.content_type,
                    upload_timestamp=ts, owner_id=doc.owner_id,
                )
                for c in chunks
            ]
            ids = [f"{doc.id}:{c.chunk_index}" for c in chunks]
            state.store.delete_document(doc.id)  # replace any previous index of this document
            state.store.add_chunks(ids, texts, embeddings, metadatas)

            doc.status = "indexed"
            doc.page_count = extracted.page_count
            doc.chunk_count = len(chunks)
            doc.char_count = len(extracted.full_text)
            doc.preview = extracted.full_text[:3000]
            doc.embedding_collection = state.store.collection_name
            doc.indexed_at = utcnow()
            db.commit()
            logger.info("Indexed document %s (%d chunks)", doc.id, len(chunks))
        except Exception as exc:
            logger.warning("Indexing failed for document %s: %s", doc.id, type(exc).__name__)
            try:
                state.store.delete_document(doc.id)
            except Exception:  # pragma: no cover
                logger.exception("Vector cleanup failed for %s", doc.id)
            db.rollback()
            doc = db.get(Document, document_id)
            if doc is not None:
                doc.status = "failed"
                doc.chunk_count = 0
                doc.error = str(exc)[:500] if isinstance(exc, ExtractionError) else f"{type(exc).__name__}: {str(exc)[:400]}"
                db.commit()


def delete_document(db: Session, state: AppState, doc: Document) -> None:
    """Remove a document from the vector store, the upload folder, and the database."""
    state.store.delete_document(doc.id)
    try:
        file_path(state, doc).unlink(missing_ok=True)
    except ValueError:  # pragma: no cover - invalid stored path
        pass
    db.delete(doc)
    db.commit()
