"""The Slipping screen, with a real sync server and a second real client."""

from __future__ import annotations

import os

import pytest
from anki.collection import Collection
from study_hub import ALICE, App, Hub

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


def _add(phone: Collection, front: str, *, leech: bool = False, kind: str = "Basic", **values):
    note = phone.new_note(phone.models.by_name(kind))
    note["Front"], note["Back"] = front, f"back of {front}"
    note.tags = ["leech"] if leech else []
    phone.add_note(note, phone.decks.id("A::B"))
    values = {"type": 2, "queue": 2, "ivl": 9, "due": phone.sched.today, "lapses": 5} | values
    for card in note.card_ids():
        for name, value in values.items():
            phone.db.execute(f"UPDATE cards SET {name} = ? WHERE id = ?", value, card)
    return note.card_ids()


def _some(phone: Collection) -> None:
    _add(phone, "often", lapses=7)
    _add(phone, "five")
    _add(phone, "four", lapses=4)
    _add(phone, "known", ivl=21)
    _add(phone, "aside", queue=-1)
    _add(phone, "paused", leech=True, queue=-1, lapses=8, ivl=30)
    _add(phone, "tagged", leech=True, lapses=6)
    _add(phone, "only tagged", leech=True, lapses=2)


def _fronts(found: dict) -> list[str]:
    assert found["slipping"] == len(found["cards"])
    return [card["front"] for card in found["cards"]]


def _act(app: App, card: int, action: str, status: int = 200) -> dict:
    return app.post(f"slipping/{card}", {"action": action}, status=status)


def _ids(app: App) -> dict[str, int]:
    return {card["front"]: card["id"] for card in app.get("slipping")["cards"]}


def test_which_cards_are_slipping(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        _some(phone)
        [often] = phone.find_cards("front:often")
        for number in range(12):
            row = (1_700_000_000_000 + number, often, -1, number % 4 + 1, 9, 9, 2500, 1000, 1)
            phone.db.execute("INSERT INTO revlog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", *row)
        by_hand = "INSERT INTO revlog VALUES (1800000000000, ?, -1, 0, 9, 9, 0, 0, 4)"
        phone.db.execute(by_hand, often)

    hub.phone(prepare=prepare)
    study_app = app()
    found = study_app.get("slipping")
    assert _fronts(found) == ["paused", "often", "tagged", "five"]
    assert [card["paused"] for card in found["cards"]] == [True, False, False, False]
    often = found["cards"][1]
    assert (often["lapses"], often["deckName"], often["back"]) == (7, "A::B", "back of often")
    # The last ten, the oldest one first.
    assert often["answers"] == [3, 4, 1, 2, 3, 4, 1, 2, 3, 4]
    for path in ("today", "progress", "adding"):
        assert study_app.get(path)["slipping"] == 4
    assert study_app.get("session", since=0)["slipping"] == 4


def test_setting_a_card_aside_and_bringing_it_back(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_some)
    study_app = app()
    ids = _ids(study_app)
    for name in ("often", "tagged"):
        assert name not in _fronts(_act(study_app, ids[name], "set-aside"))
    hub.sync(phone)
    for name in ("often", "tagged"):
        card = phone.get_card(ids[name])
        assert (card.queue, card.note().tags) == (-1, [])

    assert "often" in _fronts(_act(study_app, ids["often"], "bring-back"))
    hub.sync(phone)
    assert phone.get_card(ids["often"]).queue == 2


def test_a_card_that_anki_paused_comes_back_without_the_list(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_some)
    study_app = app()
    paused = _ids(study_app)["paused"]
    # Its interval would put it on the list again.
    phone.db.execute("UPDATE cards SET ivl = 1, usn = -1, mod = mod + 5 WHERE id = ?", paused)
    phone.sched.bury_cards([phone.find_cards("front:four")[0]])
    hub.sync(phone)
    assert "paused" not in _fronts(_act(study_app, paused, "bring-back"))
    hub.sync(phone)
    card = phone.get_card(paused)
    assert (card.queue >= 0, card.note().tags) == (True, [])


def test_a_card_left_alone_returns_when_it_is_forgotten_again(hub: Hub, app) -> None:
    phone = hub.phone(prepare=_some)
    study_app = app()
    five = _ids(study_app)["five"]
    unsent = study_app.get("slipping")["unsent"]
    left = _act(study_app, five, "leave")
    assert ("five" in _fronts(left), left["unsent"]) == (False, unsent)
    # It stays away after a restart, and is still studied.
    study_app.service.stop()
    study_app = app()
    assert "five" not in _ids(study_app)
    assert "five" in _fronts(_act(study_app, five, "undo-leave"))
    _act(study_app, five, "leave")

    turn = study_app.get("next")
    while turn["card"]["id"] != five:
        turn = study_app.answer(turn, 4)
    study_app.answer(turn, 1)
    assert "five" in _ids(study_app)
    study_app.post("sync")
    hub.sync(phone)
    assert phone.get_card(five).lapses == 6


@pytest.mark.parametrize(("action", "queue"), [("set-aside", -1), ("bring-back", 2)])
def test_two_paused_cards_of_one_note(hub: Hub, app, action: str, queue: int) -> None:
    def prepare(phone: Collection) -> None:
        _add(phone, "both", kind="Basic (and reversed card)", leech=True, queue=-1, lapses=8)

    phone = hub.phone(prepare=prepare)
    study_app = app()
    first, second = (card["id"] for card in study_app.get("slipping")["cards"])
    # They share the tag that says that Anki paused them, and the second one must not get lost.
    left = _act(study_app, first, action)
    assert [card["id"] for card in left["cards"]] == [second]
    assert _act(study_app, second, "bring-back")["cards"] == []
    hub.sync(phone)
    assert [phone.get_card(card).queue for card in (first, second)] == [queue, 2]


def test_cards_that_can_not_be_sorted_out(hub: Hub, app) -> None:
    hub.phone(prepare=_some)
    study_app = app()
    for action in ("set-aside", "bring-back", "leave"):
        _act(study_app, 999, action, status=404)
    _act(study_app, 999, "delete", status=422)
    assert len(_ids(study_app)) == 4
    assert hub.database.study_left_alone(ALICE) == {}
