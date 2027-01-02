"""The numbers of Today and Progress, against small collections made by hand."""

from __future__ import annotations

import time

import pytest
from anki.decks import DeckId, UpdateDeckConfigs

from anki_sync_hub import study_stats
from anki_sync_hub.study import StudySession, graphs

DAY = 86400


class Cards:
    """A collection without a server. Cards and answers go straight into its database."""

    def __init__(self, session: StudySession):
        self.session = session
        self.collection = session.collection
        self.answers = 0

    def add(self, deck: str = "Default", **values: int) -> int:
        collection = self.collection
        note = collection.new_note(collection.models.by_name("Basic"))
        note["Front"] = f"card {collection.note_count()}"
        collection.add_note(note, collection.decks.id(deck))
        [card] = note.card_ids()
        for name, value in values.items():
            collection.db.execute(f"UPDATE cards SET {name} = ? WHERE id = ?", value, card)
        return card

    def review(self, deck: str = "Default", interval: int = 30, due: int = 1, **values) -> int:
        """A card that comes back in `due` days."""
        due += self.collection.sched.today
        return self.add(deck, **{"type": 2, "queue": 2, "ivl": interval, "due": due} | values)

    def answer(
        self,
        card: int,
        day: float = 0,
        ease: int = 3,
        taken: int = 5000,
        before: int = 30,
        after: int = 60,
        kind: int = 1,
    ) -> None:
        """An answer so many of Anki's days ago. A whole number is just before the day's end."""
        self.answers += 1
        at = int((self.collection.sched.day_cutoff - day * DAY) * 1000) - 1000 - self.answers
        self.collection.db.execute(
            "INSERT INTO revlog VALUES (?, ?, -1, ?, ?, ?, 2500, ?, ?)",
            at,
            card,
            ease,
            after,
            before,
            taken,
            kind,
        )


@pytest.fixture
def cards(tmp_path):
    session = StudySession(1, tmp_path / "collection.anki2")
    session.open()
    yield Cards(session)
    session.close()


@pytest.mark.parametrize(
    ("days", "expected"),
    [([], 0), ([0], 1), ([0, 1, 2, 4], 3), ([1, 2], 2), ([2, 3], 0), ([0, 0, 1], 2), ([0, 2], 1)],
)
def test_days_in_a_row(cards: Cards, days: list[int], expected: int) -> None:
    card = cards.add()
    for day in days:
        cards.answer(card, day)
    assert study_stats.streak(cards.collection) == expected


def test_a_change_by_hand_is_not_an_answer(cards: Cards) -> None:
    card = cards.review(interval=30)
    cards.answer(card, 0, ease=0, kind=4, before=1, after=30)
    assert study_stats.streak(cards.collection) == 0
    assert study_stats.seconds_per_card(cards.collection) == study_stats.SECONDS_PER_CARD
    assert study_stats.progress(cards.session)["joined"] == 0


def test_a_day_starts_at_four(cards: Cards) -> None:
    collection, card = cards.collection, cards.add()
    start = (collection.sched.day_cutoff - DAY) * 1000
    for at in (start, start - 1):
        collection.db.execute(
            "INSERT INTO revlog VALUES (?, ?, -1, 3, 1, 1, 2500, 1000, 1)", at, card
        )
    days_ago = study_stats._days_ago(collection)
    assert collection.db.list(f"SELECT {days_ago} FROM revlog ORDER BY id DESC") == [0, 1]
    assert study_stats.today(cards.session)["streak"] == 2


def test_the_time_for_a_card_is_that_of_all_its_answers_on_a_day(cards: Cards) -> None:
    first, second = cards.add(), cards.add()
    # 12 and 6 seconds on one day, and 6 on another: 24 seconds for three.
    cards.answer(first, 1, taken=10_000)
    cards.answer(first, 1.1, taken=2000)
    cards.answer(second, 1, taken=6000)
    cards.answer(second, 29, taken=6000)
    cards.answer(second, 30, taken=60_000)
    assert study_stats.seconds_per_card(cards.collection) == 8
    assert study_stats.minutes_for(cards.collection, 30) == 4
    assert study_stats.minutes_for(cards.collection, 1) == 1
    assert study_stats.minutes_for(cards.collection, 0) == 0


def test_today(cards: Cards) -> None:
    for due in (-3, 0, 1, 1, 5, 29, 30):
        cards.review("A", due=due)
    cards.review("A", due=2, queue=-1)
    cards.review("A::B", due=0)
    cards.add("A::B")
    cards.add("C", type=1, queue=1, due=int(time.time()) - 5, left=1001)
    found = study_stats.today(cards.session)
    assert found["counts"] == {"review": 3, "learning": 1, "new": 1, "done": 0}
    assert [(deck["name"], deck["cards"], deck["review"]) for deck in found["decks"]] == [
        ("A", 10, 3),
        ("C", 1, 0),
    ]
    # Today's bar is what is left today, with the late card. The other bars are Anki's forecast.
    assert len(found["ahead"]) == 30
    assert {day: count for day, count in enumerate(found["ahead"]) if count} == {
        0: 5,
        1: 2,
        5: 1,
        29: 1,
    }
    due = graphs(cards.collection, "", 31).future_due.future_due
    assert found["ahead"][1:] == [due.get(day, 0) for day in range(1, 30)]
    assert found["remembered"] is None


def test_what_was_remembered_is_anki_s_own_number(cards: Cards) -> None:
    card = cards.review()
    young = cards.review(interval=5)
    for number in range(10):
        cards.answer(card, number, ease=1 if number < 2 else 2 + number % 3)
        cards.answer(young, number, ease=1 if number < 1 else 3, before=5)
    # Learning is not remembering, and last month is over.
    cards.answer(cards.add(), 3, ease=1, before=-60, after=-600, kind=0)
    cards.answer(card, 31, ease=1)
    month = graphs(cards.collection, "", 31).true_retention.month
    passed = month.young_passed + month.mature_passed
    assert (passed, month.young_failed + month.mature_failed) == (17, 3)
    assert study_stats.today(cards.session)["remembered"] == 0.85
    assert study_stats.progress(cards.session)["remembered"] == 0.85


def test_how_long_cards_are_remembered(cards: Cards) -> None:
    lengths = [1, 6, 7, 20, 21, 59, 60, 179, 180, 364, 365, 4000]
    for length in lengths:
        cards.review(interval=length)
    cards.add(type=1, queue=1, due=int(time.time()) + 600, left=1001)
    cards.review(interval=100, queue=-1)
    cards.add()
    found = study_stats.progress(cards.session)
    assert found["lengths"] == [3, 2, 2, 2, 2, 2]
    # The groups from three weeks on are the cards that are known well, as Anki counts them.
    assert found["knownWell"] == sum(found["lengths"][2:]) == 8
    counts = graphs(cards.collection, "", 31).card_counts.excluding_inactive
    assert (counts.mature, counts.young + counts.learn) == (8, 5)
    assert study_stats.today(cards.session)["knownWell"] == 8


def test_cards_that_joined_this_month(cards: Cards) -> None:
    joined, known, forgotten, earlier = (cards.review() for _ in range(4))
    cards.answer(joined, 3, before=20, after=21)
    cards.answer(joined, 2, before=10, after=40)
    cards.answer(known, 3, before=21, after=50)
    cards.answer(forgotten, 3, ease=1, before=50, after=1)
    cards.answer(earlier, 30, before=20, after=21)
    assert study_stats.progress(cards.session)["joined"] == 1


def _fsrs(cards: Cards, deck: int, own: float | None = None) -> None:
    """Switch FSRS on in Anki's own way, and give one deck its own target."""
    decks = cards.collection.decks
    options = decks.get_deck_configs_for_update(DeckId(deck))
    change = UpdateDeckConfigs(target_deck_id=deck, fsrs=True)
    change.configs.extend(extra.config for extra in options.all_config)
    change.configs[0].config.desired_retention = 0.88
    change.limits.CopyFrom(options.current_deck.limits)
    if own is not None:
        change.limits.desired_retention = own
    decks.update_deck_configs(change)


def test_decks_with_enough_reviews_and_their_targets(cards: Cards) -> None:
    decks = cards.collection.decks
    for name, answers in (("A", 15), ("A::Sub", 5), ("B", 20), ("Few", 19)):
        card = cards.review(name)
        for number in range(answers):
            cards.answer(card, number, ease=1 if number < 4 else 3)
    filtered = cards.collection.sched.get_or_create_filtered_deck(DeckId(0))
    filtered.name = "Filtered"
    filtered.config.search_terms[0].search = "deck:B"
    cards.collection.sched.add_or_update_filtered_deck(filtered)

    found = study_stats.progress(cards.session)["decks"]
    assert [(deck["name"], deck["remembered"], deck["target"]) for deck in found] == [
        ("A", 12 / 20, None),
        ("B", 16 / 20, None),
    ]
    _fsrs(cards, decks.id_for_name("B"), own=0.95)
    targets = {
        deck["name"]: deck["target"] for deck in study_stats.progress(cards.session)["decks"]
    }
    assert targets == {"A": pytest.approx(0.88), "B": pytest.approx(0.95)}


def test_nothing_is_made_up_for_an_empty_collection(cards: Cards) -> None:
    found = study_stats.progress(cards.session)
    assert (found["knownWell"], found["joined"], found["lengths"]) == (0, 0, [0] * 6)
    assert (found["remembered"], found["decks"]) == (None, [])
