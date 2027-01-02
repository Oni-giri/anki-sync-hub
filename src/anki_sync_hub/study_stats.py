"""The study app's numbers. They match what Anki Desktop shows for the same collection.

Anki's days start at 4:00, so nothing here counts from midnight. A row of the review history with
`ease = 0` is a change by hand and not an answer.
"""

from __future__ import annotations

from datetime import datetime

from anki.collection import Collection

from .study import StudySession, graphs
from .study_review import cards_waiting, deck_counts, sync_state

# A card that comes back in three weeks or later is known well.
KNOWN_DAYS = 21
MONTH_DAYS = 30
# For someone without a history yet.
SECONDS_PER_CARD = 8


def _days_ago(collection: Collection) -> str:
    """How many of Anki's days ago a row of `revlog` was written."""
    return f"(({int(collection.sched.day_cutoff)} - 1 - revlog.id / 1000) / 86400)"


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
    passed = retention.young_passed + retention.mature_passed
    total = passed + retention.young_failed + retention.mature_failed
    return passed / total if total else None


def known_well(collection: Collection) -> int:
    return collection.db.scalar(
        "SELECT count() FROM cards WHERE ivl >= ? AND queue != -1", KNOWN_DAYS
    )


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
        "date": datetime.fromtimestamp(collection.sched.day_cutoff - 86400).date().isoformat(),
        "counts": counts,
        "minutes": minutes_for(collection, left),
        "decks": [
            {
                "id": node.deck_id,
                "name": node.name,
                "cards": node.total_including_children,
                "review": node.review_count,
                "learning": node.learn_count,
                "new": node.new_count,
            }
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
