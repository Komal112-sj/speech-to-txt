from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Engine = Literal["browser", "deepgram", "manual"]


class TranscriptionCreate(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)
    title: str | None = Field(default=None, max_length=200)
    # Optional language codes from the engine (e.g. Deepgram word tags). Detected from text if omitted.
    languages: list[str] | None = None
    engine: Engine = "manual"
    duration_seconds: float = Field(default=0.0, ge=0, le=24 * 3600)

    @field_validator("text")
    @classmethod
    def text_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v


class TranscriptionUpdate(BaseModel):
    """Partial update: send only the fields you want to change."""
    text: str | None = Field(default=None, min_length=1, max_length=100_000)
    title: str | None = Field(default=None, max_length=200)

    @field_validator("text")
    @classmethod
    def text_not_blank(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if not v:
                raise ValueError("text must not be blank")
        return v


class BulkDeleteRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


class BulkDeleteResult(BaseModel):
    deleted: int
    not_found: list[int]


class TranscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    text: str
    languages: list[str]
    engine: str
    duration_seconds: float
    word_count: int
    created_at: datetime
    updated_at: datetime

    @field_validator("languages", mode="before")
    @classmethod
    def split_languages(cls, v):
        if isinstance(v, str):
            return [c for c in v.split(",") if c]
        return v

    @field_validator("created_at", "updated_at")
    @classmethod
    def assume_utc(cls, v: datetime) -> datetime:
        # SQLite drops tzinfo (values are stored in UTC); PostgreSQL returns the session time zone.
        # Always answer in UTC so clients see one consistent format.
        return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc)


class TranscriptionPage(BaseModel):
    items: list[TranscriptionOut]
    total: int
    page: int
    page_size: int


class Stats(BaseModel):
    total: int
    total_words: int
    total_duration_seconds: float
    by_language: dict[str, int]
    by_engine: dict[str, int]
