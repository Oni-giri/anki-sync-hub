"""Adding cards, in a real browser against the real hub."""

from __future__ import annotations

import pytest
import study_samples
from browser_tools import synced
from playwright.sync_api import expect
from study_hub import decks


def _open(site, size: str = "desktop"):
    page = site.page(size)
    page.goto(f"{site.address}/study/add")
    expect(page.get_by_role("heading", name="Add a card")).to_be_visible()
    return page


def _fields(page):
    return [
        page.get_by_label(label, exact=True) for label in ("Front", "Back", "Example, optional")
    ]


def _notes(site) -> list[list[str]]:
    def read(phone):
        notes = phone.db.list("SELECT id FROM notes ORDER BY id")
        return [phone.get_note(note).fields for note in notes]

    return synced(site, read)


def test_adding_with_the_keyboard_only(site, hub) -> None:
    hub.phone(prepare=decks(A=["a"], B=["b"]))
    page = _open(site)
    front, back, example = _fields(page)
    expect(front).to_be_focused()
    expect(page.get_by_role("button", name="Add card")).to_be_disabled()
    page.keyboard.press("Enter")
    expect(front).to_be_focused()
    page.keyboard.type("one")
    page.keyboard.press("Enter")
    expect(back).to_be_focused()
    page.keyboard.type("first")
    page.keyboard.press("Shift+Enter")
    page.keyboard.type("second")
    expect(back).to_have_value("first\nsecond")
    page.keyboard.press("Enter")
    expect(page.get_by_text("“one” added. 3 today.")).to_be_visible()
    for field in (front, back, example):
        expect(field).to_have_value("")
    expect(front).to_be_focused()
    assert _notes(site) == [["a", ""], ["b", ""], ["one", "first<br>second"]]

    # Undo brings the text back, and deletes the card on the other devices too.
    page.get_by_role("button", name="Undo").click()
    expect(front).to_have_value("one")
    expect(back).to_have_value("first\nsecond")
    expect(page.get_by_text("2 cards added today")).to_be_visible()
    assert _notes(site) == [["a", ""], ["b", ""]]
    assert site.errors == []


@pytest.mark.parametrize("how", [{"isComposing": True}, {"keyCode": 229}])
def test_an_enter_that_finishes_japanese_input_does_nothing(site, hub, how: dict) -> None:
    hub.phone(notes=1)
    page = _open(site)
    front, back, _example = _fields(page)
    back.fill("きおく")
    front.fill("記憶")
    back.focus()
    press = "(field, how) => field.dispatchEvent(new KeyboardEvent('keydown', {...how, ...common}))"
    press = press.replace("common", "{key: 'Enter', bubbles: true, cancelable: true}")
    back.evaluate(press, how)
    page.wait_for_timeout(300)
    expect(back).to_have_value("きおく")
    back.evaluate(press, {})
    expect(page.get_by_text("“記憶” added. 2 today.")).to_be_visible()


def test_both_ways_hints_and_the_preview(site, hub) -> None:
    hub.phone(prepare=study_samples.few)
    page = _open(site)
    front, back, example = _fields(page)
    preview = page.get_by_role("region", name="Preview")
    expect(preview.locator(".ak-front")).to_have_text("Front")
    front.fill("記憶")
    expect(page.get_by_text("You already have this card in Default.")).to_be_visible()
    front.fill("緊張")
    expect(page.get_by_text("You already have this card")).to_be_hidden()
    back.fill("tension <b>")
    example.fill("緊張しています。")
    expect(preview.locator(".ak-front")).to_have_text("緊張")
    expect(preview.get_by_role("heading", name="tension <b>")).to_be_visible()
    expect(preview.get_by_role("button", name="Other way")).to_be_hidden()

    page.get_by_role("button", name="Both ways").click()
    expect(preview.get_by_text("Card 1 of 2")).to_be_visible()
    preview.get_by_role("button", name="Other way").click()
    expect(preview.get_by_text("Card 2 of 2")).to_be_visible()
    expect(preview.locator(".ak-front")).to_contain_text("tension <b>")
    expect(page.get_by_text("Could this be two cards?")).to_be_hidden()
    back.fill("long " * 30)
    expect(page.get_by_text("Could this be two cards?")).to_be_visible()
    page.get_by_role("button", name="Add 2 cards").click()
    expect(page.get_by_text("“緊張” added. 5 today.")).to_be_visible()
    assert _notes(site)[-1] == ["緊張", ("long " * 30).strip() + "<br>緊張しています。"]
    assert site.errors == []


@pytest.mark.parametrize("arrives", [True, False])
def test_a_lost_connection_keeps_the_card_and_adds_it_once(site, hub, arrives: bool) -> None:
    hub.phone(notes=1)
    page = _open(site)
    front, back, _example = _fields(page)

    def lose(route) -> None:
        if arrives:
            route.fetch()
        route.abort()

    page.route("**/accounts/1/notes", lose)
    front.fill("new")
    back.fill("back")
    add = page.get_by_role("button", name="Add card")
    add.click()
    expect(page.get_by_role("alert")).to_contain_text("Your card is still here")
    expect(front).to_have_value("new")
    page.unroute("**/accounts/1/notes")
    add.click()
    expect(page.get_by_text("“new” added. 2 today.")).to_be_visible()
    expect(page.get_by_role("alert")).to_be_hidden()
    assert _notes(site) == [["card 0", ""], ["new", "back"]]


def test_the_form_remembers(site, hub) -> None:
    hub.phone(prepare=decks(A=["a"], B=["b"], B__C=[]))
    page = _open(site, "phone")
    front, back, _example = _fields(page)
    # A phone's keyboard would hide the page.
    expect(page.get_by_role("main")).to_be_focused()
    front.fill("half a card")
    deck = page.get_by_label("Deck")
    expect(deck.locator("option")).to_have_text(["A", "B", "B › C"])
    deck.select_option("B")
    page.get_by_role("button", name="Both ways").tap()
    page.get_by_role("link", name="Decks").tap()
    page.get_by_role("link", name="B 1 card 1 today").tap()
    page.locator(".ak-subdecks").get_by_role("link", name="C").tap()
    expect(page.get_by_text("This deck is empty")).to_be_visible()
    page.get_by_role("link", name="Add a card").tap()
    expect(front).to_have_value("half a card")
    expect(deck.locator("option:checked")).to_have_text("B › C")
    page.goto(f"{site.address}/study/add")
    expect(deck.locator("option:checked")).to_have_text("B")
    expect(page.get_by_role("button", name="Both ways")).to_have_attribute("aria-pressed", "true")
    expect(front).to_have_value("")
    expect(back).to_have_value("")
    assert site.errors == []


def test_a_collection_without_the_right_note_type(site, hub) -> None:
    def prepare(phone) -> None:
        decks(A=["a"])(phone)
        notetype = phone.models.by_name("Basic")
        phone.models.add_field(notetype, phone.models.new_field("Hint"))
        phone.models.update_dict(notetype)

    hub.phone(prepare=prepare)
    page = _open(site)
    expect(page.get_by_role("button", name="One way")).to_be_disabled()
    expect(page.get_by_text("One way is off.")).to_contain_text("choose “Basic”.")
    front, back, _example = _fields(page)
    front.fill("front")
    back.fill("back")
    page.get_by_role("button", name="Add 2 cards").click()
    expect(page.get_by_text("“front” added. 3 today.")).to_be_visible()


def test_an_account_without_cards_explains_what_to_do(site, hub) -> None:
    page = site.page()
    page.goto(f"{site.address}/study/add")
    expect(page.get_by_text("Sync from Anki once, and they appear here.")).to_be_visible()
