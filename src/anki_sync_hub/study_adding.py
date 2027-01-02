"""The Add screen: new cards, asked one way or both ways."""

from __future__ import annotations

import re
from collections.abc import Callable

from anki.collection import Collection, SearchNode
from anki.decks import DeckId
from anki.errors import NotFoundError
from anki.models import NotetypeDict
from anki.notes import Note, NoteId

from .study import StudyConflict, StudyNotFound, StudySession
from .study_cards import card_face, card_words
from .study_notes import text_to_field
from .study_review import media_url, sync_state

# What `originalStockKind` says about Anki's own note types, in every language.
ONE_WAY, BOTH_WAYS = 1, 2
_NAMES = {ONE_WAY: "Basic", BOTH_WAYS: "Basic (and reversed card)"}
_ANSWER = "{{FrontSide}}<hrid=answer>"
_SIDES = {
    ONE_WAY: [("{{0}}", f"{_ANSWER}{{{{1}}}}")],
    BOTH_WAYS: [("{{0}}", f"{_ANSWER}{{{{1}}}}"), ("{{1}}", f"{_ANSWER}{{{{0}}}}")],
}


def _sides(notetype: NotetypeDict) -> list[tuple[str, str]]:
    """The templates without white space, and with the fields by number."""
    numbers = {field["name"]: str(number) for number, field in enumerate(notetype["flds"])}

    def plain(text: str) -> str:
        named = re.sub(
            r"\{\{([^{}]+)\}\}", lambda field: f"{{{{{numbers.get(field[1], field[1])}}}}}", text
        )
        return re.sub(r"\s", "", named)

    return [(plain(template["qfmt"]), plain(template["afmt"])) for template in notetype["tmpls"]]


def stock_notetype(collection: Collection, kind: int) -> NotetypeDict | None:
    """Anki's own note type for cards that are asked one way, or both ways.

    Note types from before 2023 don't say that they are Anki's own, so there the sides tell.
    """
    with_two = sorted(
        (notetype for notetype in collection.models.all() if len(notetype["flds"]) == 2),
        key=lambda notetype: notetype["id"],
    )
    said = [notetype for notetype in with_two if notetype.get("originalStockKind") == kind]
    alike = [
        notetype
        for notetype in with_two
        if not notetype.get("originalStockKind") and _sides(notetype) == _SIDES[kind]
    ]
    return next(iter(said + alike), None)


def _way(collection: Collection, both: bool) -> NotetypeDict:
    notetype = stock_notetype(collection, BOTH_WAYS if both else ONE_WAY)
    if notetype is None:
        raise StudyConflict(_missing(BOTH_WAYS if both else ONE_WAY))
    return notetype


def _missing(kind: int) -> str:
    return (
        "Your collection has no note type for this. In Anki, open Tools, Manage Note Types, Add, "
        f"and choose “{_NAMES[kind]}”."
    )


def options(session: StudySession) -> dict[str, object]:
    """What the Add screen offers."""
    collection = session.collection
    decks = [
        {"id": deck.id, "name": deck.name}
        for deck in collection.decks.all_names_and_ids(
            skip_empty_default=True, include_filtered=False
        )
    ]
    return {
        "decks": decks,
        # Nothing, or why a way can't be used.
        "oneWay": None if stock_notetype(collection, ONE_WAY) else _missing(ONE_WAY),
        "bothWays": None if stock_notetype(collection, BOTH_WAYS) else _missing(BOTH_WAYS),
        "addedToday": added_today(collection),
    } | sync_state(session)


def added_today(collection: Collection) -> int:
    return collection.db.scalar(
        "SELECT count() FROM cards WHERE id >= ?", (collection.sched.day_cutoff - 86400) * 1000
    )


def _note(collection: Collection, front: str, back: str, example: str, both: bool) -> Note:
    note = collection.new_note(_way(collection, both))
    note.fields[0] = text_to_field(front.strip())
    note.fields[1] = text_to_field("\n".join(filter(None, (back.strip(), example.strip()))))
    return note


def preview(
    session: StudySession, *, front: str, back: str, example: str, both: bool
) -> dict[str, object]:
    """The cards as they will look, without adding them."""
    note = _note(session.collection, front, back, example, both)
    url = media_url(session.account_id)
    return {"cards": [card_face(note.ephemeral_card(n), url) for n in range(2 if both else 1)]}


def duplicate(collection: Collection, front: str) -> str | None:
    """The deck that already has a card with this front, whatever its note type."""
    field = text_to_field(front.strip())
    if not field:
        return None
    nodes = [
        SearchNode(dupe=SearchNode.Dupe(notetype_id=notetype.id, first_field=field))
        for notetype in collection.models.all_names_and_ids()
    ]
    found = collection.find_cards(collection.build_search_string(*nodes, joiner="OR"))
    if not found:
        return None
    card = collection.get_card(found[0])
    return collection.decks.name(DeckId(card.odid or card.did))


def add(
    session: StudySession,
    *,
    add_id: str,
    deck_id: int,
    front: str,
    back: str,
    example: str,
    both: bool,
) -> Callable[[Collection], dict[str, object]]:
    """Add a note, for `StudyService.change`. The same `add_id` adds it only once."""

    def operation(collection: Collection) -> dict[str, object]:
        known = session.added.get(add_id)
        if known is not None and collection.db.scalar("SELECT 1 FROM notes WHERE id = ?", known):
            note = collection.get_note(NoteId(known))
        else:
            deck = collection.decks.get(DeckId(deck_id), default=False)
            if deck is None:
                raise StudyNotFound("No such deck.")
            if deck["dyn"]:
                raise StudyConflict("Cards can't be added to a filtered deck.")
            note = _note(collection, front, back, example, both)
            collection.add_note(note, DeckId(deck_id))
            session.added[add_id] = note.id
        cards = note.cards()
        return {
            "note": {"id": note.id, "cards": len(cards), "front": card_words(cards[0])["front"]},
            "addedToday": added_today(collection),
        }

    return operation


def take_back(session: StudySession, note_id: int) -> Callable[[Collection], dict[str, object]]:
    """Delete a note that was added here a moment ago, for `StudyService.change`."""

    def operation(collection: Collection) -> dict[str, object]:
        if note_id not in session.added.values():
            raise StudyConflict("Only a card that was just added here can be taken back.")
        try:
            cards = collection.get_note(NoteId(note_id)).card_ids()
        except NotFoundError:
            # The first response got lost on its way.
            cards = []
        for card_id in cards:
            if collection.db.scalar("SELECT 1 FROM revlog WHERE cid = ? AND ease > 0", card_id):
                raise StudyConflict("This card has been studied already, so it stays.")
        collection.remove_notes([NoteId(note_id)])
        return {"addedToday": added_today(collection)}

    return operation
