from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

MAX_BATCH_SIZE = 100
MAX_ID = 2**63 - 1

ObjectId = Annotated[int, Field(ge=1, le=MAX_ID)]
ObjectIds = Annotated[list[ObjectId], Field(min_length=1, max_length=MAX_BATCH_SIZE)]


def _require_non_blank(value: str, label: str, max_length: int) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label} must not be blank.")
    if len(stripped) > max_length:
        raise ValueError(f"{label} must contain at most {max_length} characters.")
    return stripped


class OwnerSetup(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=12, max_length=1024)

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str) -> str:
        return _require_non_blank(value, "Username", 128)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str) -> str:
        return _require_non_blank(value, "Username", 128)


class SyncUserCreate(OwnerSetup):
    pass


class SyncPasswordUpdate(BaseModel):
    password: str = Field(min_length=12, max_length=1024)


class SyncUserEnabledUpdate(BaseModel):
    enabled: bool


class StudyTimezone(BaseModel):
    timezone: str = Field(min_length=1, max_length=64)


class MCPTokenCreate(BaseModel):
    sync_user_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=80)
    scopes: set[Literal["read", "write", "destructive"]] = Field(
        default_factory=lambda: {"read", "write"},
        min_length=1,
    )

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return _require_non_blank(value, "Token name", 80)


class DeckCreate(BaseModel):
    name: str = Field(min_length=1, max_length=250)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return _require_non_blank(value, "Deck name", 250)


class NoteCreate(BaseModel):
    deck: str = Field(min_length=1, max_length=250)
    fields: dict[str, str] = Field(min_length=1, max_length=100)
    note_type: str = Field(default="Basic", min_length=1, max_length=250)
    tags: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("deck")
    @classmethod
    def _validate_deck(cls, value: str) -> str:
        return _require_non_blank(value, "Deck name", 250)

    @field_validator("note_type")
    @classmethod
    def _validate_note_type(cls, value: str) -> str:
        return _require_non_blank(value, "Note type", 250)

    @field_validator("tags")
    @classmethod
    def _validate_tags(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for tag in value:
            stripped = tag.strip()
            if not stripped:
                continue
            if any(char.isspace() for char in stripped):
                raise ValueError("Tags must not contain whitespace.")
            if len(stripped) > 100:
                raise ValueError("Tags must contain at most 100 characters.")
            cleaned.append(stripped)
        return cleaned


class DeckUpdate(BaseModel):
    # Report misspelled changes instead of ignoring them.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=250)


class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: dict[str, str] | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(
        default=None, max_length=100, description="Replaces all of the note's tags."
    )


class CardsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_ids: ObjectIds
    deck: str | None = Field(
        default=None,
        min_length=1,
        max_length=250,
        description="Move the cards to this deck, which is created if needed.",
    )
    suspended: bool | None = None
    flag: int | None = Field(default=None, ge=0, le=7, description="0 removes the flag.")


class StudyModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")


class StudyAnswer(StudyModel):
    answer_id: str = Field(min_length=1, max_length=64)
    card_id: int = Field(gt=0)
    rating: int = Field(strict=True, ge=1, le=4, description="Again, Hard, Good or Easy.")
    taken_ms: int = Field(ge=0, le=86_400_000)
    reps: int | None = Field(default=None, ge=0, description="From the card, as it was shown.")


class StudyUndo(StudyModel):
    answer_id: str = Field(min_length=1, max_length=64)


class StudyNewPerDay(StudyModel):
    value: int = Field(strict=True, ge=0, le=9999)


class StudyNoteEdit(StudyModel):
    mod: int = Field(description="From the note, as it was read.")
    fields: dict[str, Annotated[str, Field(max_length=100_000)]] = Field(
        min_length=1, max_length=100, description="The fields that change, as they were read."
    )


class StudyNewNote(StudyModel):
    """Plain text. The example goes on a line of its own, below the back."""

    front: str = Field(max_length=100_000, pattern=r"\S")
    back: str = Field(max_length=100_000, pattern=r"\S")
    example: str = Field(default="", max_length=100_000)
    both: bool = Field(default=False, description="Ask it both ways, which makes two cards.")


class StudyAdd(StudyNewNote):
    add_id: str = Field(min_length=1, max_length=64, description="The same for a repeated request.")
    deck_id: int = Field(gt=0)


class StudySlipping(StudyModel):
    action: Literal["set-aside", "bring-back", "leave", "undo-leave"]


class StudySeen(StudyModel):
    """Losses that the app has shown to the user."""

    skipped_answers: int = Field(default=0, ge=0)
    lost_changes: int = Field(default=0, ge=0)
