"""The Slipping screen: cards that are forgotten again and again, and what to do about them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from anki.cards import Card, CardId
from anki.collection import Collection
from anki.consts import QUEUE_TYPE_SUSPENDED
from anki.decks import DeckId
from anki.errors import NotFoundError

from .db import Database
from .study import StudyNotFound, StudyService, StudySession
from .study_cards import card_words
from .study_review import sync_state
from .study_stats import KNOWN_DAYS

# Anki itself calls a card a leech after eight.
FORGOTTEN = 5
LEECH = "leech"
SHOWN = 100
ANSWERS = 10

Action = Literal["set-aside", "bring-back", "leave", "undo-leave"]

_SEARCH = (
    f"(prop:lapses>={FORGOTTEN} prop:ivl<{KNOWN_DAYS} -is:suspended) OR (tag:{LEECH} is:suspended)"
)


def _slipping(session: StudySession, database: Database) -> list[CardId]:
    """The cards on the list, the most forgotten ones first."""
    found = session.collection.find_cards(_SEARCH, order="c.lapses DESC, c.id")
    left_alone = database.study_left_alone(session.account_id)
    if not left_alone:
        return list(found)
    lapses = dict(session.collection.db.all("SELECT id, lapses FROM cards WHERE lapses > 0"))
    # A card that was left alone comes back when it is forgotten again.
    return [card for card in found if lapses.get(card, 0) > left_alone.get(card, -1)]


def count(session: StudySession, database: Database) -> dict[str, int]:
    """For the navigation, which shows it on every screen."""
    return {"slipping": len(_slipping(session, database))}


def cards(session: StudySession, database: Database) -> dict[str, object]:
    found = _slipping(session, database)
    collection = session.collection
    return {
        "slipping": len(found),
        "cards": [_row(collection, collection.get_card(card_id)) for card_id in found[:SHOWN]],
    } | sync_state(session)


def _row(collection: Collection, card: Card) -> dict[str, object]:
    answers = collection.db.list(
        "SELECT ease FROM revlog WHERE cid = ? AND ease > 0 ORDER BY id DESC LIMIT ?",
        card.id,
        ANSWERS,
    )
    return {
        "id": card.id,
        "noteId": card.nid,
        "deckName": collection.decks.name(DeckId(card.odid or card.did)),
        "lapses": card.lapses,
        "paused": card.queue == QUEUE_TYPE_SUSPENDED,
        "answers": answers[::-1],
    } | card_words(card)


def act(
    study: StudyService, session: StudySession, database: Database, card_id: int, action: Action
) -> dict[str, object]:
    """Do what the user chose for a card, and return the new list."""
    account = session.account_id
    if action == "leave":
        database.leave_study_card_alone(account, card_id, _card(session.collection, card_id).lapses)
    elif action == "undo-leave":
        database.watch_study_card(account, card_id)
    else:
        operation = _set_aside if action == "set-aside" else _bring_back
        hide = study.change(session, operation(card_id))
        if hide is not None:
            database.leave_study_card_alone(account, card_id, hide)
    return cards(session, database)


def _card(collection: Collection, card_id: int) -> Card:
    try:
        return collection.get_card(CardId(card_id))
    except NotFoundError as error:
        raise StudyNotFound("No such card.") from error


def _untag(collection: Collection, card: Card) -> bool:
    """Take Anki's mark away, unless it also stands for another paused card of the note."""
    others = collection.db.scalar(
        "SELECT count() FROM cards WHERE nid = ? AND id != ? AND queue = ?",
        card.nid,
        card.id,
        QUEUE_TYPE_SUSPENDED,
    )
    if not others:
        collection.tags.bulk_remove([card.nid], LEECH)
    return not others


# Both return the lapses of the card if it still has to be hidden from the list.


def _set_aside(card_id: int) -> Callable[[Collection], int | None]:
    def operation(collection: Collection) -> int | None:
        card = _card(collection, card_id)
        collection.sched.suspend_cards([card.id])
        return None if _untag(collection, card) else card.lapses

    return operation


def _bring_back(card_id: int) -> Callable[[Collection], int | None]:
    def operation(collection: Collection) -> int | None:
        card = _card(collection, card_id)
        paused = card.note().has_tag(LEECH)
        collection.sched.unsuspend_cards([card.id])
        _untag(collection, card)
        # A card that Anki had paused would be on the list again at once.
        return card.lapses if paused else None

    return operation
