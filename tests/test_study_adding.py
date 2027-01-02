"""Adding cards, with a real sync server and a second real client."""

from __future__ import annotations

import os

import pytest
from anki.collection import Collection
from anki.decks import DeckId
from study_hub import Hub, answer, decks

from anki_sync_hub.study_adding import BOTH_WAYS, ONE_WAY, stock_notetype

network = pytest.mark.skipif(
    os.environ.get("RUN_NETWORK_TESTS") != "1",
    reason="set RUN_NETWORK_TESTS=1 to permit local loopback servers",
)


@pytest.fixture
def collection(tmp_path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    yield collection
    collection.close()


def _rename(collection: Collection, old: str, new: str, *fields: str) -> None:
    notetype = collection.models.by_name(old)
    notetype["name"] = new
    for field, name in zip(list(notetype["flds"]), fields, strict=False):
        collection.models.rename_field(notetype, field, name)
    collection.models.update_dict(notetype)


def _forget_kinds(collection: Collection) -> None:
    """Make the note types look as if they came from an older Anki."""
    for notetype in collection.models.all():
        notetype["originalStockKind"] = 0
        collection.models.update_dict(notetype)


@pytest.mark.parametrize("old", [False, True])
def test_note_types_are_found_in_every_language(collection: Collection, old: bool) -> None:
    _rename(collection, "Basic", "Basique", "Recto", "Verso")
    _rename(collection, "Basic (and reversed card)", "Basique (et inverse)", "Recto", "Verso")
    # These look like the others at a glance.
    _rename(collection, "Basic (type in the answer)", "Basic", "Front", "Back")
    if old:
        _forget_kinds(collection)
    assert stock_notetype(collection, ONE_WAY)["name"] == "Basique"
    assert stock_notetype(collection, BOTH_WAYS)["name"] == "Basique (et inverse)"


def test_a_note_type_with_other_fields_is_not_used(collection: Collection) -> None:
    notetype = collection.models.by_name("Basic")
    collection.models.add_field(notetype, collection.models.new_field("Hint"))
    collection.models.update_dict(notetype)
    assert stock_notetype(collection, ONE_WAY) is None
    # A copy from before that change still does.
    both = collection.models.by_name("Basic (and reversed card)")
    copy = collection.models.copy(both)
    copy["name"] = "Copy"
    collection.models.update_dict(copy)
    assert stock_notetype(collection, BOTH_WAYS)["id"] == both["id"]


def _card(deck: int, **values) -> dict:
    return {"addId": "add-1", "deckId": deck, "front": "front", "back": "back"} | values


@network
def test_added_cards_reach_another_client(hub: Hub, app) -> None:
    phone = hub.phone(prepare=decks(A=["a"], A__B=["b"]))
    study_app = app()
    offered = study_app.get("adding")
    assert [deck["name"] for deck in offered["decks"]] == ["A", "A::B"]
    assert (offered["oneWay"], offered["bothWays"], offered["addedToday"]) == (None, None, 2)

    deck = phone.decks.id_for_name("A::B")
    one = _card(deck, front=" <b> & 緊張 \n", back="two\nlines ", example=" 緊張しています。")
    added = study_app.post("notes", one)
    assert (added["note"]["cards"], added["note"]["front"]) == (1, "<b> & 緊張")
    assert (added["addedToday"], added["unsent"]) == (3, 0)
    both = study_app.post("notes", _card(deck, addId="add-2", both=True))
    assert (both["note"]["cards"], both["addedToday"]) == (2, 5)

    hub.sync(phone)
    note = phone.get_note(added["note"]["id"])
    assert note.fields == ["&lt;b&gt; &amp; 緊張", "two<br>lines<br>緊張しています。"]
    assert note.note_type()["name"] == "Basic"
    assert [card.did for card in note.cards()] == [deck]
    assert phone.get_note(both["note"]["id"]).note_type()["name"] == "Basic (and reversed card)"


@network
def test_a_repeated_request_adds_once(hub: Hub, app) -> None:
    phone = hub.phone(notes=1)
    study_app = app()
    first = study_app.post("notes", _card(1))
    assert study_app.post("notes", _card(1))["note"] == first["note"]
    # The same card with another name is another card.
    assert study_app.post("notes", _card(1, addId="add-2"))["note"] != first["note"]
    hub.sync(phone)
    assert phone.note_count() == 3


@network
def test_taking_a_card_back(hub: Hub, app) -> None:
    phone = hub.phone(notes=1)
    study_app = app()
    added = study_app.post("notes", _card(1, both=True))
    path = f"notes/{added['note']['id']}"
    hub.sync(phone)
    assert study_app.send("DELETE", path)["addedToday"] == 1
    study_app.send("DELETE", path)
    hub.sync(phone)
    assert (phone.note_count(), phone.card_count()) == (1, 1)
    # After this, the same request adds it again.
    assert study_app.post("notes", _card(1))["addedToday"] == 2


@network
def test_only_a_new_card_of_this_app_can_be_taken_back(hub: Hub, app) -> None:
    phone = hub.phone(notes=1)
    study_app = app()
    [other] = phone.find_notes("")
    study_app.send("DELETE", f"notes/{other}", status=409)
    added = study_app.post("notes", _card(1))["note"]["id"]
    hub.sync(phone)
    # The phone studies it, and the app learns that only when it tries to delete it.
    phone.sched.bury_notes([other])
    answer(phone)
    hub.sync(phone)
    refused = study_app.send("DELETE", f"notes/{added}", status=409)
    assert refused["detail"] == "This card has been studied already, so it stays."
    study_app.service.stop()
    app().send("DELETE", f"notes/{added}", status=409)
    hub.sync(phone)
    assert phone.note_count() == 2


@network
def test_what_can_not_be_added(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        decks(A=["a"])(phone)
        filtered = phone.sched.get_or_create_filtered_deck(DeckId(0))
        filtered.name = "Filtered"
        filtered.config.search_terms[0].search = "deck:A"
        phone.sched.add_or_update_filtered_deck(filtered)
        notetype = phone.models.by_name("Basic")
        phone.models.add_field(notetype, phone.models.new_field("Hint"))
        phone.models.update_dict(notetype)

    phone = hub.phone(prepare=prepare)
    study_app = app()
    deck = phone.decks.id_for_name("A")
    offered = study_app.get("adding")
    assert [deck["name"] for deck in offered["decks"]] == ["A"]
    assert offered["bothWays"] is None
    assert "choose “Basic”." in offered["oneWay"]
    assert study_app.post("notes", _card(deck), status=409)["detail"] == offered["oneWay"]
    for values, status in (
        ({"deckId": 999}, 404),
        ({"deckId": phone.decks.id_for_name("Filtered")}, 409),
        ({"front": " \n"}, 422),
        ({"back": ""}, 422),
        ({"back": "x" * 100_001}, 422),
    ):
        study_app.post("notes", _card(deck, both=True) | values, status=status)
    hub.sync(phone)
    assert phone.note_count() == 1


@network
def test_an_account_without_cards_gets_none_from_here(hub: Hub, app) -> None:
    study_app = app()
    assert study_app.get("adding")["noCards"] is True
    study_app.post("notes", _card(1), status=409)


@network
def test_duplicates_are_found_in_every_note_type(hub: Hub, app) -> None:
    def prepare(phone: Collection) -> None:
        decks(A=["a & b"], A__B=["記憶"])(phone)
        cloze = phone.new_note(phone.models.by_name("Cloze"))
        cloze["Text"] = "{{c1::x}}"
        phone.add_note(cloze, phone.decks.id("C"))
        for front, deck in (("<b>bold</b>", "D"), ("1 &lt; 2", "E")):
            note = phone.new_note(phone.models.by_name("Basic (and reversed card)"))
            note["Front"] = front
            phone.add_note(note, phone.decks.id(deck))
        # A card in a filtered deck still belongs to its own.
        filtered = phone.sched.get_or_create_filtered_deck(DeckId(0))
        filtered.config.search_terms[0].search = "deck:D"
        phone.sched.add_or_update_filtered_deck(filtered)

    hub.phone(prepare=prepare)
    study_app = app()
    for front, deck in (
        ("記憶", "A::B"),
        (" 記憶 ", "A::B"),
        ("bold", "D"),
        ("1 < 2", "E"),
        ("{{c1::x}}", "C"),
        ("記", None),
        ("", None),
        ('"x" :y* (', None),
    ):
        assert study_app.get("duplicate", front=front)["deck"] == deck, front


@network
def test_the_preview_is_the_card_as_it_will_be(hub: Hub, app) -> None:
    phone = hub.phone(notes=1)
    study_app = app()
    fields = {"front": "緊張", "back": "tension", "example": "<i>緊張</i>"}
    cards = study_app.post("preview", fields | {"both": True})["cards"]
    assert [card["front"]["html"] for card in cards] == [
        "緊張",
        "tension<br>&lt;i&gt;緊張&lt;/i&gt;",
    ]
    assert (cards[0]["kind"], cards[0]["size"], cards[0]["lang"]) == ("plain", "sign", "zh")
    assert cards[0]["back"]["details"] == ["&lt;i&gt;緊張&lt;/i&gt;"]
    assert len(study_app.post("preview", fields)["cards"]) == 1

    added = study_app.post("notes", _card(1, **fields))["note"]["id"]
    study_app.post("sync")
    while (turn := study_app.get("next"))["card"]["noteId"] != added:
        study_app.answer(turn, 4)
    for side in ("front", "back"):
        assert turn["card"][side] == cards[0][side]
    hub.sync(phone)
    assert phone.note_count() == 2
