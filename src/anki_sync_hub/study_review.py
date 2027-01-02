"""Reviewing: which card comes next, what an answer does, and undo.

Every function works on a session that `StudyService.open` has locked.
"""

from __future__ import annotations

import re
import time

from anki.cards import Card
from anki.consts import QUEUE_TYPE_LRN, QUEUE_TYPE_PREVIEW
from anki.decks import DeckId
from anki.errors import NotFoundError
from anki.scheduler.v3 import SchedulingStates

from .study import (
    HandedCard,
    StudyConflict,
    StudyNotFound,
    StudySession,
    UndoStep,
    build_answer,
    scheduling_states,
)
from .study_cards import card_face

# For requests that are sent again.
KEPT_RESPONSES = 50

# Anki writes "<10m" with an invisible character on each side of the number.
_ISOLATES = str.maketrans("", "", "\u2068\u2069")
_TIME = re.compile(r"(<?)([\d.]+)(s|m|h|d|mo|y)")
_UNITS = {"s": "sec", "m": "min", "h": "hour", "d": "day", "mo": "month", "y": "year"}


def media_url(account_id: int) -> str:
    """Where the browser finds the files of an account."""
    return f"/api/study/accounts/{account_id}/media/"


def _spoken(label: str) -> str:
    """Write out one of Anki's button times: "10m" becomes "10 min"."""
    label = label.translate(_ISOLATES)
    match = _TIME.fullmatch(label)
    if match is None:
        return label
    under, number, unit = match.groups()
    plural = "" if number == "1" or unit in {"s", "m"} else "s"
    return f"{'Under ' if under else ''}{number} {_UNITS[unit]}{plural}"


# Cards that come back after some minutes. Their `due` is a time.
_MINUTES = f"cards.queue IN ({QUEUE_TYPE_LRN}, {QUEUE_TYPE_PREVIEW})"


def _deck_node(session: StudySession, deck_id: int | None):
    tree = session.collection.sched.deck_due_tree()
    if deck_id is None:
        return tree
    node = session.collection.decks.find_deck_in_tree(tree, DeckId(deck_id))
    if node is None:
        raise StudyNotFound("No such deck.")
    return node


def _scope(session: StudySession, deck_id: int | None) -> str:
    """A condition on `cards` for one deck with its subdecks, or for all."""
    if deck_id is None:
        return "true"
    ids = session.collection.decks.deck_and_child_ids(DeckId(deck_id))
    return f"cards.did IN ({','.join(str(int(deck)) for deck in ids)})"


def _still_due(session: StudySession) -> str:
    """A condition on `cards` that have to be seen again before the day ends."""
    sched = session.collection.sched
    return (
        f"({_MINUTES} AND cards.due < {int(sched.day_cutoff)} "
        f"OR cards.queue IN (2, 3) AND cards.due <= {int(sched.today)})"
    )


def done_today(session: StudySession, deck_id: int | None) -> int:
    """Count the cards answered since the day started that don't come back today."""
    day_start = (session.collection.sched.day_cutoff - 86400) * 1000
    return session.collection.db.scalar(
        "SELECT count(DISTINCT cards.id) FROM revlog JOIN cards ON cards.id = revlog.cid "
        f"WHERE revlog.id >= ? AND revlog.ease > 0 AND {_scope(session, deck_id)} "
        f"AND NOT {_still_due(session)}",
        day_start,
    )


def in_scope(session: StudySession, deck_id: int | None) -> str:
    """The same as `_scope`, for a deck that the browser names."""
    _deck_node(session, deck_id)
    return _scope(session, deck_id)


def cards_waiting(session: StudySession, deck_id: int | None) -> dict[str, int] | None:
    """The learning cards that come back later today, and when the first one does."""
    cards, first = session.collection.db.first(
        "SELECT count(), min(due) FROM cards "
        f"WHERE {_MINUTES} AND due < ? AND {_scope(session, deck_id)}",
        session.collection.sched.day_cutoff,
    )
    return {"cards": cards, "at": first} if cards else None


def next_card(session: StudySession, deck_id: int | None) -> dict[str, object]:
    """Hand out the next card of one deck, or of all decks in order."""
    return _next(session, deck_id) | _since(session)


def _next(session: StudySession, deck_id: int | None) -> dict[str, object]:
    collection = session.collection
    node = _deck_node(session, deck_id)
    session.handed = None
    if deck_id is None:
        decks = [child.deck_id for child in node.children if cards_left(child)]
    else:
        decks = [deck_id]
    for deck in decks:
        if collection.decks.get_current_id() != deck:
            collection.decks.set_current(DeckId(deck))
            session.steps.append(UndoStep())
        queued = collection.sched.get_queued_cards(fetch_limit=1).cards
        if queued:
            card = Card(collection, backend_card=queued[0].card)
            return _hand_out(session, deck_id, card, queued[0].states)
    waiting = cards_waiting(session, deck_id)
    if waiting:
        later = {"nextAt": waiting["at"], "nextCards": waiting["cards"]}
        return _shape(session, deck_id, "waiting") | later
    return _shape(session, deck_id, "finished")


def current_card(session: StudySession, deck_id: int | None) -> dict[str, object]:
    """Hand out the card that the user should be looking at."""
    return _current(session, deck_id) | _since(session)


def _current(session: StudySession, deck_id: int | None) -> dict[str, object]:
    handed = session.handed
    # Another client can have changed it, and another tab can have asked for another deck.
    if handed is not None and session.collection.db.scalar(
        f"SELECT 1 FROM cards WHERE id = ? AND mod = ? AND {_scope(session, deck_id)}",
        handed.card_id,
        handed.modified,
    ):
        return _hand_out_again(session, deck_id, handed.card_id)
    return _next(session, deck_id)


def _times_answered(session: StudySession, card: Card) -> int:
    """Tell whether an answer is new. `reps` leaves out decks that don't reschedule."""
    return card.reps + session.collection.db.scalar(
        "SELECT count() FROM revlog WHERE cid = ? AND type = 3 AND factor = 0 AND ease > 0",
        card.id,
    )


def answer(
    session: StudySession,
    deck_id: int | None,
    *,
    answer_id: str,
    card_id: int,
    reps: int | None,
    rating: int,
    taken: int,
) -> dict[str, object]:
    """Save an answer and hand out the next card."""
    if answer_id in session.responses:
        # The first response got lost on its way.
        return session.responses[answer_id] | _since(session)
    # An unknown deck must be refused before anything changes.
    _deck_node(session, deck_id)
    collection, handed = session.collection, session.handed
    try:
        card = collection.get_card(card_id)
    except NotFoundError:
        card = None
    # The number of answers tells whether this one is new. If the collection was closed since, only
    # the app knows which one it has seen.
    if handed is not None and card_id == handed.card_id and reps is None:
        reps = handed.reps
    fits = card is not None and card.queue >= 0 and _times_answered(session, card) == reps
    # The engine must not see an answer that it would refuse, because that clears the undo history.
    if not fits or (handed is not None and card_id != handed.card_id):
        if handed is not None and card_id == handed.card_id:
            session.handed = None
        raise StudyConflict("This card was already answered on another device.")

    states = scheduling_states(collection, card_id)
    if handed is not None and card.mod == handed.modified:
        # The user chose by the times on the buttons. Only the start can differ, after 4:00.
        shown = SchedulingStates()
        shown.CopyFrom(handed.states)
        shown.current.CopyFrom(states.current)
        states = shown
    collection.sched.answer_card(build_answer(collection, card, states, rating, taken))
    session.steps.append(UndoStep(answer_id, card_id, rating))
    session.undone = None
    turn = session.responses[answer_id] = _next(session, deck_id)
    if len(session.responses) > KEPT_RESPONSES:
        session.responses.popitem(last=False)
    return turn | _since(session)


def undo(session: StudySession, deck_id: int | None, answer_id: str | None) -> dict[str, object]:
    """Take back the last answer and hand out its card again.

    `answer_id` says which one the user saw. Without it, a repeated request would take back two.
    """
    collection, steps = session.collection, session.steps
    _deck_node(session, deck_id)
    if session.undone is not None and answer_id == session.undone.answer_id:
        return current_card(session, deck_id)
    last = _last_answer(session)
    if last is None or answer_id not in (None, last.answer_id):
        raise StudyConflict("This answer can't be undone any more.")
    while True:
        step = steps.pop()
        expected = "Answer Card" if step.card_id else "Select Deck"
        if collection.undo_status().undo != expected:
            steps.clear()
            raise StudyConflict("This answer can't be undone any more.")
        collection.undo()
        if step.card_id:
            break
    session.undone = step
    return _hand_out_again(session, deck_id, step.card_id) | _since(session)


def _last_answer(session: StudySession) -> UndoStep | None:
    return next((step for step in reversed(session.steps) if step.card_id), None)


def _hand_out_again(session: StudySession, deck_id: int | None, card_id: int) -> dict[str, object]:
    card = session.collection.get_card(card_id)
    return _hand_out(session, deck_id, card, scheduling_states(session.collection, card_id))


def _hand_out(
    session: StudySession, deck_id: int | None, card: Card, states: SchedulingStates
) -> dict[str, object]:
    collection = session.collection
    reps = _times_answered(session, card)
    session.handed = HandedCard(card.id, reps, card.mod, states)
    return _shape(session, deck_id, "card") | {
        "card": {
            "id": card.id,
            "noteId": card.nid,
            "deckId": card.did,
            "deckName": collection.decks.name(card.did),
            "reps": reps,
            "times": [_spoken(label) for label in collection.sched.describe_next_states(states)],
            **card_face(card, media_url(session.account_id)),
        }
    }


def cards_left(node) -> int:
    """What is left today in a deck of Anki's deck tree."""
    return node.review_count + node.learn_count + node.new_count


def deck_counts(session: StudySession, deck_id: int | None, node) -> dict[str, int]:
    """What is left today in a deck, or in all decks if `node` is the whole tree."""
    nodes = node.children if deck_id is None else [node]
    return {
        "review": sum(node.review_count for node in nodes),
        "learning": sum(node.learn_count for node in nodes),
        "new": sum(node.new_count for node in nodes),
        "done": done_today(session, deck_id),
    }


def _shape(session: StudySession, deck_id: int | None, state: str) -> dict[str, object]:
    return {
        "state": state,
        # For the end of the review. The clock of the browser can be wrong.
        "now": int(time.time() * 1000),
        "dayStart": (session.collection.sched.day_cutoff - 86400) * 1000,
        "counts": deck_counts(session, deck_id, _deck_node(session, deck_id)),
    }


def _since(session: StudySession) -> dict[str, object]:
    """What can change after an answer, so that a repeated request must not get the old state."""
    last = _last_answer(session)
    undo = {"rating": last.rating, "answerId": last.answer_id} if last else None
    return {"undo": undo} | sync_state(session)


def sync_state(session: StudySession) -> dict[str, object]:
    """What every response says about the sync."""
    session.count_unsent()
    state: dict[str, object] = {
        "syncedAt": session.synced_at,
        "unsent": session.unsent,
        "syncFailed": session.failed,
        "noCards": session.server_is_empty or session.collection.is_empty(),
    }
    files = session.media_progress()
    if files is not None:
        state["gettingMedia"] = files
    if session.saved.skipped_answers:
        state["skippedAnswers"] = session.saved.skipped_answers
    if session.saved.lost_changes:
        state["lostChanges"] = session.saved.lost_changes
    return state
