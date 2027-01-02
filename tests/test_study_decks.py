"""The Decks screen and editing, with a real sync server and a second real client."""

from __future__ import annotations

import os

import pytest
from anki.collection import Collection
from anki.decks import DeckId
from study_hub import App, Hub, decks, reviews
from study_hub import answer as answer_in

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


def _deck(app: App, phone: Collection, name: str) -> dict:
    return app.get(f"decks/{phone.decks.id_for_name(name)}")["deck"]


def _cards(app: App, phone: Collection, name: str, **params) -> dict:
    return app.get(f"decks/{phone.decks.id_for_name(name)}/cards", **params)


def _notes(phone: Collection, deck: str, *notes: tuple[str, str]) -> None:
    for front, back in notes:
        note = phone.new_note(phone.models.by_name("Basic"))
        note["Front"], note["Back"] = front, back
        phone.add_note(note, phone.decks.id(deck))


def _schedule(phone: Collection, front: str, **values: int) -> int:
    [card] = phone.find_cards(f'"front:{front}"')
    for name, value in values.items():
        phone.db.execute(f"UPDATE cards SET {name} = ? WHERE id = ?", value, card)
    return card


def test_a_deck_counts_its_subdecks(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        decks(A=["new", "growing", "known", "aside"], A__B=["sub 1", "sub 2"], A__B__C=["deep"])(
            phone
        )
        _schedule(phone, "growing", type=2, queue=2, ivl=20, due=phone.sched.today)
        _schedule(phone, "known", type=2, queue=2, ivl=21, due=phone.sched.today + 3)
        _schedule(phone, "aside", type=2, queue=-1, ivl=300)

    phone = hub.phone(prepare=prepare)
    study_app = app()
    deck = _deck(study_app, phone, "A")
    assert (deck["name"], deck["cards"], deck["parents"]) == ("A", 7, [])
    assert deck["stages"] == {"notStarted": 4, "growing": 1, "knownWell": 1}
    assert (deck["review"], deck["new"], deck["done"], deck["lastStudied"]) == (1, 4, 0, None)
    [sub] = deck["subdecks"]
    assert (sub["name"], sub["cards"], sub["new"]) == ("B", 3, 3)

    inner = _deck(study_app, phone, "A::B::C")
    assert [parent["name"] for parent in inner["parents"]] == ["A", "B"]
    assert inner["parents"][1]["id"] == sub["id"]
    study_app.answer(study_app.get("next", deck=inner["id"]), 4)
    assert _deck(study_app, phone, "A::B::C")["lastStudied"] == 0
    assert _deck(study_app, phone, "A")["done"] == 1
    assert study_app.send("GET", "decks/999", status=404)["detail"] == "No such deck."
    study_app.send("GET", "decks/999/cards", status=404)


def test_cards_come_in_the_order_they_are_studied(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        names = ["new 1", "new 2", "aside", "late", "tomorrow", "month", "buried", "learning"]
        decks(A=names)(phone)
        today, cutoff = phone.sched.today, phone.sched.day_cutoff
        review = {"type": 2, "queue": 2, "ivl": 9}
        _schedule(phone, "aside", type=2, queue=-1)
        _schedule(phone, "late", **review, due=today - 4)
        _schedule(phone, "tomorrow", **review, due=today + 1)
        _schedule(phone, "month", **review, due=today + 30)
        _schedule(phone, "buried", type=2, queue=-2, ivl=9, due=today)
        _schedule(phone, "learning", type=1, queue=1, due=cutoff + 60)

    phone = hub.phone(prepare=prepare)
    found = _cards(app(), phone, "A")
    assert [(card["front"], card["comes"]) for card in found["cards"]] == [
        ("learning", 1),
        ("late", 0),
        ("buried", 1),
        ("tomorrow", 1),
        ("month", 30),
        ("new 1", "new"),
        ("new 2", "new"),
        ("aside", "aside"),
    ]


def test_pages_of_cards(hub: Hub, app) -> None:
    phone = hub.phone(prepare=decks(A=[f"card {n:03}" for n in range(120)], B=["other"]))
    study_app = app()
    pages = [_cards(study_app, phone, "A", offset=offset) for offset in (0, 50, 100, 150)]
    assert [len(page["cards"]) for page in pages] == [50, 50, 20, 0]
    assert {page["total"] for page in pages} == {120}
    fronts = [card["front"] for page in pages for card in page["cards"]]
    assert fronts == [f"card {n:03}" for n in range(120)]
    assert len(_cards(study_app, phone, "A", offset=10, limit=3)["cards"]) == 3
    study_app.send("GET", f"decks/{phone.decks.id_for_name('A')}/cards", status=422, limit=51)


def test_a_search_takes_every_character_as_it_is(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        _notes(
            phone,
            'Odd "x" :y* (deck)_',
            ('say "x" :y* now', "one"),
            ("x y", "two"),
            ("salt &amp; pepper", "three"),
            ("R&amp;D &lt; 1", "five"),
            ("100% a_b \\ c", "four"),
            ("aXb", "the capital of Australia"),
        )
        _notes(phone, "Other", ('say "x" :y* now', "elsewhere"))

    phone = hub.phone(prepare=prepare)
    study_app = app()

    def find(text: str) -> list[str]:
        found = _cards(study_app, phone, 'Odd "x" :y* (deck)_', search=text)
        assert found["total"] == len(found["cards"])
        return [card["back"] for card in found["cards"]]

    assert find('"x" :y*') == ["one"]
    assert find("salt & pepper") == ["three"]
    assert find("R&D") == find("<") == ["five"]
    assert find("a_b") == find("%") == find("\\") == ["four"]
    assert find("AUSTRALIA capital") == ["the capital of Australia"]
    for nothing in ("(", ")", "-", "or", "deck:*", "*", '"', "re:.*", "is:new"):
        assert find(nothing) == (["one"] if nothing in {"*", '"'} else [])
    assert len(find("  ")) == 6
    study_app.send("GET", "decks/1/cards", status=422, search="x" * 201)


def test_a_filtered_deck_borrows_its_cards(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        decks(A=["a1", "a2"])(phone)
        filtered = phone.sched.get_or_create_filtered_deck(DeckId(0))
        filtered.name = "Filtered"
        filtered.config.search_terms[0].search = "front:a1"
        phone.sched.add_or_update_filtered_deck(filtered)

    phone = hub.phone(prepare=prepare)
    study_app = app()
    assert _cards(study_app, phone, "A")["total"] == 2
    assert _cards(study_app, phone, "Filtered")["total"] == 1
    assert _deck(study_app, phone, "A")["stages"]["notStarted"] == 2
    filtered = _deck(study_app, phone, "Filtered")
    assert filtered["newPerDay"] is None
    study_app.send("PUT", f"decks/{filtered['id']}/new-per-day", {"value": 5}, status=409)


def test_new_cards_a_day_change_one_deck_only(hub: Hub, app) -> None:
    fronts = [f"{n}" for n in range(30)]
    phone = hub.phone(prepare=decks(A=fronts, B=fronts))
    a, b = phone.decks.id_for_name("A"), phone.decks.id_for_name("B")
    study_app = app()
    assert _deck(study_app, phone, "A")["newPerDay"] == 20
    changed = study_app.send("PUT", f"decks/{a}/new-per-day", {"value": 8})["deck"]
    assert (changed["newPerDay"], changed["new"]) == (8, 8)
    assert _deck(study_app, phone, "B")["newPerDay"] == 20

    # It arrives with a normal sync, and the options that both decks share stay as they are.
    hub.sync(phone)
    assert phone.decks.get(a)["newLimit"] == 8
    assert phone.decks.get(b)["newLimit"] is None
    assert phone.decks.config_dict_for_deck_id(a)["new"]["perDay"] == 20
    assert study_app.send("PUT", f"decks/{a}/new-per-day", {"value": 0})["deck"]["new"] == 0
    for wrong in (-1, 10_000, "8", 1.5, None):
        study_app.send("PUT", f"decks/{a}/new-per-day", {"value": wrong}, status=422)
    study_app.send("PUT", "decks/999/new-per-day", {"value": 5}, status=404)


def _note(app: App, turn: dict) -> dict:
    return app.get(f"notes/{turn['card']['noteId']}")["note"]


def test_an_edit_reaches_another_client_and_keeps_what_it_did_not_touch(hub: Hub, app) -> None:
    back = '<b style="color: red">bold</b><script>alert(1)</script>'
    phone = hub.phone(prepare=lambda phone: _notes(phone, "A", ("one<div>two</div>", back)))
    study_app = app()
    turn = study_app.get("next")
    note = _note(study_app, turn)
    assert note["fields"] == [
        {"name": "Front", "value": "one\ntwo", "formatted": False},
        {"name": "Back", "value": back, "formatted": True},
    ]
    path = f"notes/{note['id']}"
    change = {"mod": note["mod"], "fields": {"Front": "1 < 2\nand <b>"}}
    edited = study_app.send("PATCH", path, change)
    assert edited["unsent"] == 0
    assert edited["note"]["fields"][0]["value"] == "1 < 2\nand <b>"
    assert edited["note"]["cards"] == [
        {"id": turn["card"]["id"], "front": "1 < 2 and <b>", "back": "bold"}
    ]
    hub.sync(phone)
    [note_id] = phone.find_notes("")
    assert phone.get_note(note_id).fields == ["1 &lt; 2<br>and &lt;b&gt;", back]

    formatted = {"mod": edited["note"]["mod"], "fields": {"Back": "<i>kept</i>"}}
    study_app.send("PATCH", path, formatted)
    hub.sync(phone)
    assert phone.get_note(note_id).fields[1] == "<i>kept</i>"


def test_an_edit_does_not_overwrite_another_one(hub: Hub, app) -> None:
    phone = hub.phone(prepare=lambda phone: _notes(phone, "A", ("front", "back")))
    study_app = app()
    note = _note(study_app, study_app.get("next"))
    path, fields = f"notes/{note['id']}", {"Front": "mine"}
    other = phone.get_note(note["id"])
    other["Back"], other.mod = "theirs", note["mod"] + 5
    phone.update_note(other)
    phone.db.execute("UPDATE notes SET mod = ?", note["mod"] + 5)
    hub.sync(phone)

    # The change is only on the server so far, and is still noticed.
    refused = study_app.send("PATCH", path, {"mod": note["mod"], "fields": fields}, status=409)
    assert refused["detail"] == "This card was changed on another device."
    assert refused["note"]["fields"][1]["value"] == "theirs"
    study_app.send("PATCH", path, {"mod": refused["note"]["mod"], "fields": fields})
    hub.sync(phone)
    assert phone.get_note(note["id"]).fields == ["mine", "theirs"]


def test_edits_that_can_not_be_saved(hub: Hub, app) -> None:
    phone = hub.phone(prepare=lambda phone: _notes(phone, "A", ("front", "back")))
    study_app = app()
    note = _note(study_app, study_app.get("next"))
    path, mod = f"notes/{note['id']}", note["mod"]
    empty = study_app.send("PATCH", path, {"mod": mod, "fields": {"Front": " \n"}}, status=422)
    assert empty["detail"] == "“Front” can’t be empty."
    study_app.send("PATCH", path, {"mod": mod, "fields": {"Hint": "x"}}, status=404)
    study_app.send("PATCH", path, {"mod": mod, "fields": {}}, status=422)
    study_app.send("PATCH", path, {"mod": mod, "fields": {"Back": "x" * 100_001}}, status=422)
    study_app.send("PATCH", "notes/999", {"mod": mod, "fields": {"Front": "x"}}, status=404)
    study_app.send("GET", "notes/999", status=404)
    study_app.post("sync")
    hub.sync(phone)
    assert phone.get_note(note["id"]).fields == ["front", "back"]


def test_an_edit_during_a_review_ends_undo_and_loses_nothing(hub: Hub, app) -> None:
    phone = hub.phone(notes=3)
    study_app = app()
    turn = study_app.answer(study_app.get("next"), 3)
    note = _note(study_app, turn)
    hub.stop_server()
    change = {"mod": note["mod"], "fields": {"Back": "new"}}
    edited = study_app.send("PATCH", f"notes/{note['id']}", change)
    assert (edited["syncFailed"], edited["unsent"]) == (True, 1)
    again = study_app.get("next")
    assert (again["card"]["id"], again["undo"]) == (turn["card"]["id"], None)
    assert again["card"]["back"]["html"] == "new"
    study_app.answer(turn, 4)

    hub.start_server()
    assert study_app.post("sync")["unsent"] == 0
    hub.sync(phone)
    assert [rating for _card, rating, _taken in reviews(phone)] == [3, 4]
    assert phone.get_note(note["id"])["Back"] == "new"


def test_decks_notice_answers_of_another_client(hub: Hub, app) -> None:
    phone = hub.phone(prepare=decks(A=["a1", "a2"]))
    phone.decks.set_current(phone.decks.id_for_name("A"))
    study_app = app()
    assert _deck(study_app, phone, "A")["new"] == 2
    answer_in(phone, 4)
    hub.sync(phone)
    hub.time += 60
    study_app.get("today")
    deck = _deck(study_app, phone, "A")
    assert (deck["new"], deck["done"], deck["lastStudied"]) == (1, 1, 0)
