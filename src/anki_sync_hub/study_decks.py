"""The Decks screen: one deck, its cards, and how many new ones come each day."""

from __future__ import annotations

from collections.abc import Callable

from anki.cards import Card
from anki.collection import Collection, SearchNode
from anki.consts import QUEUE_TYPE_SUSPENDED
from anki.decks import DeckId

from .study import StudyConflict, StudyNotFound, StudySession
from .study_cards import card_words
from .study_review import deck_counts, deck_node, deck_row, sync_state
from .study_stats import KNOWN_DAYS

# Learning cards are due at a time in seconds, and all others on a day.
_TIMES = 1_000_000_000
# What comes first, then what was never seen, then what is set aside.
_SOONEST = f"c.queue = {QUEUE_TYPE_SUSPENDED}, c.type = 0, c.due < {_TIMES}, c.due, c.id"


def _belongs(collection: Collection, deck_id: int) -> str:
    """A condition on cards of a deck and its subdecks, as in Anki's own search.

    A card in a filtered deck also belongs to the deck it came from.
    """
    ids = ",".join(str(int(deck)) for deck in collection.decks.deck_and_child_ids(DeckId(deck_id)))
    return f"(cards.did IN ({ids}) OR cards.odid IN ({ids}))"


def deck(session: StudySession, deck_id: int) -> dict[str, object]:
    collection = session.collection
    node = deck_node(session, deck_id)
    belongs = _belongs(collection, deck_id)
    not_started, growing, known = collection.db.first(
        "SELECT coalesce(sum(type = 0), 0), coalesce(sum(type != 0 AND ivl < ?), 0), "
        "coalesce(sum(type != 0 AND ivl >= ?), 0) "
        f"FROM cards WHERE queue != {QUEUE_TYPE_SUSPENDED} AND {belongs}",
        KNOWN_DAYS,
        KNOWN_DAYS,
    )
    last = collection.db.scalar(
        "SELECT max(revlog.id) FROM revlog JOIN cards ON cards.id = revlog.cid "
        f"WHERE revlog.ease > 0 AND {belongs}"
    )
    cutoff = collection.sched.day_cutoff
    return {
        "deck": deck_row(node)
        | {
            "parents": [
                {"id": parent["id"], "name": parent["name"].split("::")[-1]}
                for parent in collection.decks.parents(DeckId(deck_id))
            ],
            "subdecks": [deck_row(child) for child in node.children],
            "done": deck_counts(session, deck_id, node)["done"],
            "stages": {"notStarted": not_started, "growing": growing, "knownWell": known},
            "lastStudied": None if last is None else int((cutoff - 1 - last / 1000) // 86400),
            "newPerDay": _new_per_day(collection, deck_id),
        }
    } | sync_state(session)


def _new_per_day(collection: Collection, deck_id: int) -> int | None:
    """The deck's own limit, or the one of its options. A filtered deck has neither."""
    if collection.decks.is_filtered(DeckId(deck_id)):
        return None
    own = collection.decks.get(DeckId(deck_id)).get("newLimit")
    if own is not None:
        return own
    return collection.decks.config_dict_for_deck_id(DeckId(deck_id))["new"]["perDay"]


def set_new_per_day(deck_id: int, value: int) -> Callable[[Collection], None]:
    """Set the limit of this deck alone, for `StudyService.change`.

    Its options can belong to other decks too, and stay as they are.
    """

    def operation(collection: Collection) -> None:
        found = collection.decks.get(DeckId(deck_id), default=False)
        if found is None:
            raise StudyNotFound("No such deck.")
        if collection.decks.is_filtered(DeckId(deck_id)):
            raise StudyConflict("A filtered deck has no limit for new cards.")
        found["newLimit"] = value
        collection.decks.update_dict(found)

    return operation


def cards(
    session: StudySession, deck_id: int, search: str, limit: int, offset: int
) -> dict[str, object]:
    """Some cards of a deck, the next ones to be studied first."""
    collection = session.collection
    deck_node(session, deck_id)
    query = collection.build_search_string(
        SearchNode(deck=collection.decks.name(DeckId(deck_id))),
        *(SearchNode(literal_text=word) for word in search.split()),
    )
    found = collection.find_cards(query, order=_SOONEST)
    return {
        "total": len(found),
        "cards": [
            _card_row(collection, collection.get_card(card_id))
            for card_id in found[offset : offset + limit]
        ],
    } | sync_state(session)


def _card_row(collection: Collection, card: Card) -> dict[str, object]:
    return {"id": card.id, "noteId": card.nid, "comes": _comes(collection, card)} | card_words(card)


def _comes(collection: Collection, card: Card) -> int | str:
    """In how many days a card comes, or why it has no day."""
    if card.queue == QUEUE_TYPE_SUSPENDED:
        return "aside"
    if card.type == 0:
        return "new"
    sched = collection.sched
    if card.due >= _TIMES:
        days = (card.due - sched.day_cutoff) // 86400 + 1
    else:
        # In a filtered deck, a card can be studied now.
        days = card.due - sched.today
    # A buried card waits at least until tomorrow.
    return max(1 if card.queue < 0 else 0, days)
