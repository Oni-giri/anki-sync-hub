"""The study app's numbers. They match what Anki Desktop shows for the same collection.

Anki's days start at 4:00, so nothing here counts from midnight. A row of the review history with
`ease = 0` is a change by hand and not an answer.
"""

from __future__ import annotations

from datetime import datetime

from anki.collection import Collection, SearchNode
from anki.decks import DeckId

from .study import StudySession, graphs
from .study_cards import card_words
from .study_review import cards_left, cards_waiting, deck_counts, deck_row, in_scope, sync_state

# A card that comes back in three weeks or later is known well.
KNOWN_DAYS = 21
MONTH_DAYS = 30
# For someone without a history yet.
SECONDS_PER_CARD = 8


def _days_ago(collection: Collection) -> str:
    """How many of Anki's days ago a row of `revlog` was written."""
    return f"(({int(collection.sched.day_cutoff)} - 1 - revlog.id / 1000) / 86400)"


def _date(collection: Collection) -> str:
    """Today, as Anki sees it: at 3:00 it is still yesterday."""
    return datetime.fromtimestamp(collection.sched.day_cutoff - 86400).date().isoformat()


def seconds_per_card(collection: Collection) -> float:
    """How long one card takes on one day, with all its answers."""
    days_ago = _days_ago(collection)
    milliseconds, cards = collection.db.first(
        f"SELECT coalesce(sum(time), 0), count(DISTINCT cid || ' ' || {days_ago}) "
        f"FROM revlog WHERE ease > 0 AND {days_ago} < {MONTH_DAYS}"
    )
    return milliseconds / cards / 1000 if cards else SECONDS_PER_CARD


def minutes_for(collection: Collection, cards: int) -> int:
    return max(1, round(cards * seconds_per_card(collection) / 60)) if cards else 0


def streak(collection: Collection) -> int:
    """Days in a row with an answer, up to today, or up to yesterday if there is none today."""
    days = collection.db.list(
        f"SELECT DISTINCT {_days_ago(collection)} AS day FROM revlog WHERE ease > 0 ORDER BY day"
    )
    if not days or days[0] > 1:
        return 0
    first = days[0]
    return next((n for n, day in enumerate(days) if day != first + n), len(days))


def remembered(retention) -> float | None:
    """The share of reviews that were not forgotten, or nothing if there were none."""
    total = _reviews(retention)
    return (retention.young_passed + retention.mature_passed) / total if total else None


def _reviews(retention) -> int:
    passed = retention.young_passed + retention.mature_passed
    return passed + retention.young_failed + retention.mature_failed


def known_well(collection: Collection) -> int:
    return collection.db.scalar(
        "SELECT count() FROM cards WHERE ivl >= ? AND queue != -1", KNOWN_DAYS
    )


def session_since(session: StudySession, since: int, deck_id: int | None) -> dict[str, object]:
    """The answers since a time in milliseconds: the end of a review."""
    collection = session.collection
    rows = collection.db.all(
        "SELECT revlog.cid, revlog.ease, revlog.time FROM revlog "
        "JOIN cards ON cards.id = revlog.cid "
        f"WHERE revlog.id >= ? AND revlog.ease > 0 AND {in_scope(session, deck_id)} "
        "ORDER BY revlog.id",
        since,
    )
    first: dict[int, int] = {}
    for card_id, rating, _taken in rows:
        first.setdefault(card_id, rating)
    tree = collection.sched.deck_due_tree()
    left = {node.deck_id: node for node in tree.children if cards_left(node)}
    following = max(left.values(), key=cards_left, default=None)
    counts = deck_counts(session, None, tree)
    tomorrow = graphs(collection, "", 2).future_due.future_due.get(1, 0)
    return {
        "date": _date(collection),
        # The first answer counts. A forgotten card comes back until it is known.
        "cards": [
            {"id": card_id, "rating": rating} | card_words(collection.get_card(card_id))
            for card_id, rating in first.items()
        ],
        "minutes": max(1, round(sum(taken for *_row, taken in rows) / 60_000)) if rows else 0,
        "left": counts["review"] + counts["learning"] + counts["new"],
        "waiting": cards_waiting(session, None),
        "deck": collection.decks.name(DeckId(deck_id)) if deck_id else None,
        "next": None
        if following is None
        else {
            "id": following.deck_id,
            "name": following.name,
            "cards": cards_left(following),
            "minutes": minutes_for(collection, cards_left(following)),
        },
        "tomorrow": {"reviews": tomorrow, "minutes": minutes_for(collection, tomorrow)},
        "streak": streak(collection),
    } | sync_state(session)


def today(session: StudySession) -> dict[str, object]:
    """Everything on the Today screen."""
    collection = session.collection
    tree = collection.sched.deck_due_tree()
    counts = deck_counts(session, None, tree)
    left = counts["review"] + counts["learning"] + counts["new"]
    numbers = graphs(collection, "", MONTH_DAYS + 1)
    due = numbers.future_due.future_due
    # Today's bar is what is left today. What is late is part of that.
    ahead = [left, *(due.get(day, 0) for day in range(1, MONTH_DAYS))]
    share = remembered(numbers.true_retention.month)
    return {
        "date": _date(collection),
        "counts": counts,
        "minutes": minutes_for(collection, left),
        "decks": [
            deck_row(node)
            for node in tree.children
            # Anki hides its own default deck in the same way.
            if node.deck_id != 1 or node.total_including_children or len(tree.children) == 1
        ],
        "ahead": ahead,
        "waiting": None if left else cards_waiting(session, None),
        "tomorrowMinutes": minutes_for(collection, ahead[1]),
        "remembered": share,
        "streak": streak(collection),
        "knownWell": known_well(collection),
    } | sync_state(session)


# Days until a card comes back. The third group is where a card starts to be known well.
GROUPS = (1, 7, KNOWN_DAYS, 60, 180, 365)
# With fewer reviews, one answer would move the number too much.
ENOUGH_REVIEWS = 20


def progress(session: StudySession) -> dict[str, object]:
    """Everything on the Progress screen."""
    collection = session.collection
    joined = collection.db.scalar(
        f"SELECT count(DISTINCT cid) FROM revlog WHERE ease > 0 AND ivl >= {KNOWN_DAYS} "
        f"AND lastIvl < {KNOWN_DAYS} AND {_days_ago(collection)} < {MONTH_DAYS}"
    )
    starts = [0, *GROUPS[1:]]
    ends = [*GROUPS[1:], "1e9"]
    sums = ", ".join(
        f"coalesce(sum(ivl >= {start} AND ivl < {end}), 0)"
        for start, end in zip(starts, ends, strict=True)
    )
    lengths = collection.db.first(f"SELECT {sums} FROM cards WHERE type != 0 AND queue != -1")
    decks = []
    for node in collection.sched.deck_due_tree().children:
        deck = collection.decks.get(DeckId(node.deck_id))
        if deck["dyn"]:
            continue
        search = collection.build_search_string(SearchNode(deck=deck["name"]))
        retention = graphs(collection, search, MONTH_DAYS + 1).true_retention.month
        if _reviews(retention) >= ENOUGH_REVIEWS:
            decks.append(
                {
                    "id": node.deck_id,
                    "name": node.name,
                    "remembered": remembered(retention),
                    "target": _target(collection, deck),
                }
            )
    return {
        "knownWell": known_well(collection),
        "joined": joined,
        "lengths": lengths,
        "remembered": remembered(graphs(collection, "", MONTH_DAYS + 1).true_retention.month),
        "decks": decks,
    } | sync_state(session)


def _target(collection: Collection, deck: dict) -> float | None:
    """The share of cards that FSRS aims for. Without FSRS there is none."""
    if not collection.get_config("fsrs", False):
        return None
    own = deck.get("desiredRetention")
    if own is not None:
        # This one is a percentage.
        return own / 100
    return collection.decks.config_dict_for_deck_id(DeckId(deck["id"]))["desiredRetention"]
