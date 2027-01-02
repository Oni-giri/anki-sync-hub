"""Reading and changing the text of notes.

A field is HTML. If it has only text and line breaks, the user edits it as plain text. Anything else
is edited as the HTML it is, so that saving never takes formatting away.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from html.parser import HTMLParser

from anki.collection import Collection
from anki.errors import NotFoundError
from anki.notes import Note, NoteId

from .study import StudyConflict, StudyInvalid, StudyNotFound
from .study_cards import card_words, language


class _PlainParser(HTMLParser):
    """Read text, `br` and `div` as lines, and notice everything else."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines = [""]
        self.formatted = False
        # A block ended or starts here, so the next content gets its own line.
        self._apart = False

    def _settle(self) -> None:
        if self._apart:
            self.lines.append("")
            self._apart = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if attrs or tag not in {"br", "div"}:
            self.formatted = True
        elif tag == "br":
            self._settle()
            self.lines.append("")
        else:
            self._apart = self._apart or bool(self.lines[-1])

    def handle_endtag(self, tag: str) -> None:
        if tag == "div":
            self._apart = self._apart or bool(self.lines[-1])
        elif tag != "br":
            self.formatted = True

    def handle_data(self, data: str) -> None:
        if data:
            self._settle()
            # In HTML, these are spaces.
            self.lines[-1] += re.sub(r"[\r\n]+", " ", data)

    def handle_comment(self, data: str) -> None:
        self.formatted = True

    handle_decl = handle_pi = unknown_decl = handle_comment


def field_to_text(field: str) -> str | None:
    """A field as plain text, or nothing if that would lose formatting."""
    parser = _PlainParser()
    parser.feed(field)
    parser.close()
    return None if parser.formatted else "\n".join(parser.lines)


def text_to_field(text: str) -> str:
    return "<br>".join(re.split(r"\r\n|\r|\n", html.escape(text, quote=False)))


def _find(collection: Collection, note_id: int) -> Note:
    try:
        return collection.get_note(NoteId(note_id))
    except NotFoundError as error:
        raise StudyNotFound("No such card.") from error


def _shape(note: Note) -> dict[str, object]:
    fields = []
    for name, field in note.items():
        text = field_to_text(field)
        shown = {"name": name, "value": field if text is None else text, "formatted": text is None}
        lang = language(shown["value"], shown["value"])
        fields.append(shown | {"lang": lang} if lang else shown)
    return {"id": note.id, "mod": note.mod, "fields": fields}


def read_note(collection: Collection, note_id: int) -> dict[str, object]:
    return _shape(_find(collection, note_id))


class NoteChanged(StudyConflict):
    """Someone else changed the note since it was read. `note` is how it is now."""

    def __init__(self, note: dict[str, object]):
        super().__init__("This card was changed on another device.")
        self.note = note


def edit_note(
    note_id: int, modified: int, fields: dict[str, str]
) -> Callable[[Collection], dict[str, object]]:
    """Change some fields, for `StudyService.change`. They come back as they were read."""

    def operation(collection: Collection) -> dict[str, object]:
        note = _find(collection, note_id)
        if note.mod != modified:
            raise NoteChanged(_shape(note))
        for name, value in fields.items():
            if name not in note:
                raise StudyNotFound(f"This card has no field named “{name}”.")
            if name == note.keys()[0] and not value.strip():
                # Anki finds duplicates by this field, and refuses such a note too.
                raise StudyInvalid(f"“{name}” can’t be empty.")
            plain = field_to_text(note[name]) is not None
            note[name] = text_to_field(value) if plain else value
        collection.update_note(note)
        note.load()
        cards = [{"id": card.id} | card_words(card) for card in note.cards()]
        return _shape(note) | {"cards": cards}

    return operation
