"""REST API: CRUD for stored transcriptions, export and dashboard stats."""
import csv
import io
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..language import auto_title, detect_languages, normalise_codes, word_count
from ..models import Transcription
from ..schemas import Stats, TranscriptionCreate, TranscriptionOut, TranscriptionPage, TranscriptionUpdate

router = APIRouter(prefix="/api/transcriptions", tags=["transcriptions"])


def _apply_filters(stmt, q: str | None, language: str | None, engine: str | None):
    """Shared search/filter logic for the list and export endpoints."""
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transcription.title.ilike(like), Transcription.text.ilike(like)))
    if language:
        code = language.strip().lower()
        # Match the code as a whole item in the comma-separated list
        stmt = stmt.where(("," + Transcription.languages + ",").like(f"%,{code},%"))
    if engine:
        stmt = stmt.where(Transcription.engine == engine)
    return stmt


def _csv_safe(value):
    """Stop spreadsheet apps from treating a cell as a formula (CSV injection)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _get_or_404(db: Session, transcription_id: int) -> Transcription:
    obj = db.get(Transcription, transcription_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Transcription not found")
    return obj


@router.post("", response_model=TranscriptionOut, status_code=status.HTTP_201_CREATED)
def create_transcription(payload: TranscriptionCreate, db: Session = Depends(get_db)):
    langs = normalise_codes(payload.languages) or detect_languages(payload.text)
    obj = Transcription(
        title=(payload.title or "").strip() or auto_title(payload.text),
        text=payload.text,
        languages=",".join(langs),
        engine=payload.engine,
        duration_seconds=round(payload.duration_seconds, 2),
        word_count=word_count(payload.text),
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("", response_model=TranscriptionPage)
def list_transcriptions(
    q: str | None = Query(default=None, max_length=200, description="Search in title and text"),
    language: str | None = Query(default=None, max_length=8, description="Language code, e.g. hi"),
    engine: str | None = Query(default=None, max_length=20),
    sort: Literal["newest", "oldest", "longest"] = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = _apply_filters(select(Transcription), q, language, engine)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    order = {
        "newest": (Transcription.created_at.desc(), Transcription.id.desc()),
        "oldest": (Transcription.created_at.asc(), Transcription.id.asc()),
        "longest": (Transcription.word_count.desc(), Transcription.id.desc()),
    }[sort]
    items = db.scalars(stmt.order_by(*order).offset((page - 1) * page_size).limit(page_size)).all()
    return TranscriptionPage(items=items, total=total, page=page, page_size=page_size)


EXPORT_FIELDS = ["id", "title", "text", "languages", "engine", "duration_seconds", "word_count", "created_at", "updated_at"]


@router.get("/export")
def export_transcriptions(
    format: Literal["csv", "json"] = "csv",
    q: str | None = Query(default=None, max_length=200),
    language: str | None = Query(default=None, max_length=8),
    engine: str | None = Query(default=None, max_length=20),
    db: Session = Depends(get_db),
):
    """Download every transcription matching the filters (same filters as the list)."""
    stmt = _apply_filters(select(Transcription), q, language, engine)
    rows = [TranscriptionOut.model_validate(t) for t in db.scalars(stmt.order_by(Transcription.created_at.desc(), Transcription.id.desc()))]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")

    if format == "json":
        body = json.dumps([r.model_dump(mode="json") for r in rows], ensure_ascii=False, indent=2)
        media, ext = "application/json; charset=utf-8", "json"
    else:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(EXPORT_FIELDS)
        for r in rows:
            d = r.model_dump(mode="json")
            d["languages"] = ",".join(d["languages"])
            writer.writerow([_csv_safe(d[f]) for f in EXPORT_FIELDS])
        # BOM so Excel opens UTF-8 (Devanagari) correctly
        body = "\ufeff" + buf.getvalue()
        media, ext = "text/csv; charset=utf-8", "csv"

    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="transcriptions-{stamp}.{ext}"'},
    )


@router.get("/stats", response_model=Stats)
def get_stats(db: Session = Depends(get_db)):
    total, words, duration = db.execute(
        select(
            func.count(Transcription.id),
            func.coalesce(func.sum(Transcription.word_count), 0),
            func.coalesce(func.sum(Transcription.duration_seconds), 0.0),
        )
    ).one()
    by_language: dict[str, int] = {}
    for (langs,) in db.execute(select(Transcription.languages)):
        for code in filter(None, (langs or "").split(",")):
            by_language[code] = by_language.get(code, 0) + 1
    by_engine = {e: n for e, n in db.execute(select(Transcription.engine, func.count()).group_by(Transcription.engine))}
    return Stats(
        total=total,
        total_words=int(words),
        total_duration_seconds=float(duration),
        by_language=dict(sorted(by_language.items(), key=lambda kv: -kv[1])),
        by_engine=by_engine,
    )


@router.get("/{transcription_id}", response_model=TranscriptionOut)
def get_transcription(transcription_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, transcription_id)


@router.put("/{transcription_id}", response_model=TranscriptionOut)
def update_transcription(transcription_id: int, payload: TranscriptionUpdate, db: Session = Depends(get_db)):
    obj = _get_or_404(db, transcription_id)
    if payload.text is not None and payload.text != obj.text:
        obj.text = payload.text
        obj.word_count = word_count(payload.text)
        obj.languages = ",".join(detect_languages(payload.text))
    if payload.title is not None:
        obj.title = payload.title.strip() or auto_title(obj.text)
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/{transcription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transcription(transcription_id: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, transcription_id)
    db.delete(obj)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
