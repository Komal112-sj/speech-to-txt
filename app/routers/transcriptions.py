"""REST API: CRUD for stored transcriptions + dashboard stats."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..language import auto_title, detect_languages, normalise_codes, word_count
from ..models import Transcription
from ..schemas import BulkDeleteRequest, BulkDeleteResult, Stats, TranscriptionCreate, TranscriptionOut, TranscriptionPage, TranscriptionUpdate

router = APIRouter(prefix="/api/transcriptions", tags=["transcriptions"])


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
    stmt = select(Transcription)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transcription.title.ilike(like), Transcription.text.ilike(like)))
    if language:
        code = language.strip().lower()
        # Match the code as a whole item in the comma-separated list
        stmt = stmt.where(("," + Transcription.languages + ",").like(f"%,{code},%"))
    if engine:
        stmt = stmt.where(Transcription.engine == engine)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    order = {
        "newest": (Transcription.created_at.desc(), Transcription.id.desc()),
        "oldest": (Transcription.created_at.asc(), Transcription.id.asc()),
        "longest": (Transcription.word_count.desc(), Transcription.id.desc()),
    }[sort]
    items = db.scalars(stmt.order_by(*order).offset((page - 1) * page_size).limit(page_size)).all()
    return TranscriptionPage(items=items, total=total, page=page, page_size=page_size)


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


@router.post("/bulk-delete", response_model=BulkDeleteResult)
def bulk_delete_transcriptions(payload: BulkDeleteRequest, db: Session = Depends(get_db)):
    """Delete up to 100 transcriptions in one transaction. Unknown ids are reported, not treated as errors."""
    ids = list(dict.fromkeys(payload.ids))  # de-duplicate, keep order
    existing = set(db.scalars(select(Transcription.id).where(Transcription.id.in_(ids))))
    if existing:
        db.execute(delete(Transcription).where(Transcription.id.in_(existing)))
        db.commit()
    return BulkDeleteResult(deleted=len(existing), not_found=[i for i in ids if i not in existing])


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
