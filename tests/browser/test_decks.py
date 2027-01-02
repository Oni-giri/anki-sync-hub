"""The decks, their cards and the edit window, in a real browser against the real hub."""

from __future__ import annotations

import re

import study_samples
from browser_tools import synced
from playwright.sync_api import expect


def _open(site, size: str = "desktop", path: str = "/study/decks"):
    page = site.page(size)
    page.goto(f"{site.address}{path}")
    return page


def _rows(page):
    return page.locator(".ak-cards > li")


def test_a_deck_with_ten_thousand_cards(site, hub) -> None:
    hub.phone(prepare=study_samples.large)
    page = _open(site)
    expect(page.get_by_role("heading", name="Large")).to_be_visible()
    expect(page.get_by_text("10,000 cards, not studied yet")).to_be_visible()
    expect(_rows(page)).to_have_count(50)
    page.get_by_role("button", name="Show 50 more").click()
    expect(_rows(page)).to_have_count(100)
    expect(page.get_by_text("100 of 10,000")).to_be_visible()

    find = page.get_by_role("searchbox", name="Find a card in this deck")
    find.fill('"x" :y*')
    expect(_rows(page)).to_have_count(1)
    expect(_rows(page)).to_contain_text("The odd one")
    expect(page.get_by_text("1 card found")).to_be_attached()
    find.fill("nothing like this")
    expect(page.get_by_text("No card matches “nothing like this”.")).to_be_visible()
    find.fill("Word 123")
    expect(_rows(page)).to_have_count(20)
    find.fill("")
    expect(_rows(page)).to_have_count(50)

    # Down into the subdecks and back up. The deck above them stays marked in the list.
    subdecks = page.locator(".ak-subdecks")
    subdecks.get_by_role("link", name="Nouns").click()
    expect(page.get_by_role("heading", name="Nouns")).to_be_visible()
    subdecks.get_by_role("link", name="Common").click()
    expect(page.get_by_role("heading", name="Common")).to_be_visible()
    expect(page.get_by_text("5,000 cards")).to_be_visible()
    expect(page.locator('.ak-list [aria-current="true"]')).to_contain_text("Large")
    above = page.get_by_role("navigation", name="Decks above this one")
    expect(above.get_by_role("link")).to_have_text(["Large", "Nouns"])
    above.get_by_role("link", name="Large").click()
    expect(subdecks.get_by_role("link")).to_have_count(2)
    page.go_back()
    expect(page.get_by_role("heading", name="Common")).to_be_visible()
    page.get_by_role("button", name="Study 20 cards").click()
    expect(page.get_by_text("Large › Nouns › Common")).to_be_visible()
    assert site.errors == []


def test_new_cards_a_day(site, hub) -> None:
    hub.phone(prepare=study_samples.large)
    page = _open(site)
    value = page.get_by_role("textbox", name="New cards a day")
    expect(value).to_have_value("20")
    expect(page.get_by_text("You will have started them all in about 16 months.")).to_be_visible()
    sent = []
    page.on(
        "request", lambda request: request.method == "PUT" and sent.append(request.post_data_json)
    )
    more = page.get_by_role("button", name="More new cards a day")
    more.evaluate("(button) => { for (let n = 0; n < 10; n++) button.click(); }")
    expect(value).to_have_value("30")
    expect(page.get_by_role("button", name="Study 30 cards")).to_be_visible()
    expect(page.get_by_role("link", name="Large 10,000 cards 30 today")).to_be_visible()
    # Quick clicks don't make ten syncs, and the last one counts.
    assert sent == [{"value": 21}, {"value": 30}]

    value.fill("0")
    value.press("Enter")
    expect(page.get_by_text("No new cards for now. Reviews go on.")).to_be_visible()
    expect(page.get_by_role("button", name="Fewer new cards a day")).to_be_disabled()
    value.fill("many")
    value.press("Enter")
    expect(value).to_have_value("0")
    limit = synced(site, lambda phone: phone.decks.by_name("Large")["newLimit"])
    assert limit == 0

    site.web.stop()
    more.click()
    expect(page.get_by_text("No connection to the hub. Nothing was changed.")).to_be_visible()
    expect(value).to_have_value("0")


def test_editing_a_card_from_its_deck(site, hub) -> None:
    hub.phone(prepare=study_samples.large)
    page = _open(site)
    page.get_by_role("link", name="Small").click()
    row = page.get_by_role("button", name="Edit Fett Bold")
    row.click()
    dialog = page.get_by_role("dialog", name="Edit card")
    front, back = dialog.get_by_label("Front"), dialog.get_by_label("Back")
    expect(front).to_be_focused()
    # Formatting is shown as it is, so that saving can't take it away.
    expect(front).to_have_value("<b>Fett</b> Bold")
    expect(dialog.get_by_text("This field has formatting.")).to_have_count(1)
    expect(back).to_have_value("one\ntwo")

    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(row).to_be_focused()
    page.keyboard.press("Enter")
    back.fill("1 < 2\nthree")
    dialog.get_by_role("button", name="Save card").click()
    expect(dialog).to_be_hidden()
    expect(_rows(page)).to_contain_text("1 < 2 three")
    expect(row).to_be_focused()
    fields = synced(site, lambda phone: phone.get_note(phone.find_notes("deck:Small")[0]).fields)
    assert fields == ["<b>Fett</b> Bold", "1 &lt; 2<br>three"]
    assert site.errors == []


def test_an_edit_that_can_not_be_saved_keeps_its_text(site, hub) -> None:
    phone = hub.phone(prepare=study_samples.few)
    page = _open(site)
    _rows(page).first.get_by_role("button").click()
    dialog = page.get_by_role("dialog", name="Edit card")
    front, back = dialog.get_by_label("Front"), dialog.get_by_label("Back")
    front.fill("mine")

    # Another device changes the other field meanwhile.
    def change(phone) -> int:
        [note_id] = phone.find_notes("記憶")
        note = phone.get_note(note_id)
        note["Back"] = "theirs"
        phone.update_note(note)
        phone.db.execute("UPDATE notes SET mod = mod + 9 WHERE id = ?", note_id)
        return note_id

    note_id = change(phone)
    synced(site, lambda _phone: None)
    save = dialog.get_by_role("button", name="Save card")
    save.click()
    expect(dialog.get_by_role("alert")).to_contain_text("changed on another device")
    expect(front).to_have_value("mine")
    expect(back).to_have_value("theirs")

    site.web.stop()
    save.click()
    expect(dialog.get_by_role("alert")).to_contain_text("Your text is still here")
    site.web.start()
    save.click()
    expect(dialog).to_be_hidden()
    assert synced(site, lambda phone: phone.get_note(note_id).fields) == ["mine", "theirs"]


def test_editing_in_the_middle_of_a_review(site, hub) -> None:
    hub.phone(prepare=study_samples.few)
    page = _open(site, path="/study/review")
    show = page.get_by_role("button", name="Show answer")
    good = page.get_by_role("button", name=re.compile("^Good"))
    expect(show).to_be_focused()
    page.keyboard.press("Space")
    expect(good).to_be_focused()
    page.keyboard.press("3")
    expect(page.get_by_role("button", name="Undo good")).to_be_enabled()
    page.keyboard.press("Space")
    expect(good).to_be_focused()

    edit = page.get_by_role("button", name="Edit this card")
    edit.click()
    dialog = page.get_by_role("dialog", name="Edit card")
    front = dialog.get_by_label("Front")
    expect(front).to_be_focused()
    # These keys write, and don't answer.
    page.keyboard.press("End")
    page.keyboard.type(" 1234")
    dialog.get_by_role("button", name="Save card").click()
    expect(dialog).to_be_hidden()
    expect(page.frame_locator("iframe").get_by_text("1234")).to_be_visible()
    expect(good).to_be_focused()
    expect(page.get_by_role("button", name="Undo")).to_be_disabled()
    page.keyboard.press("3")
    expect(show).to_be_focused()
    # The edit took the first answer along, and leaving sends the second.
    page.get_by_role("button", name="Stop here, your answers are kept").click()
    expect(page.get_by_text("Synced just now")).to_be_visible()
    ratings = synced(site, lambda phone: phone.db.list("SELECT ease FROM revlog ORDER BY id"))
    assert ratings == [3, 3]
    assert site.errors == []


def test_the_way_back_on_a_phone(site, hub) -> None:
    hub.phone(prepare=study_samples.large)
    page = _open(site, "phone")
    heading = page.get_by_role("heading", name="Large")
    expect(page.get_by_role("link", name=re.compile("^Large"))).to_be_visible()
    expect(heading).to_be_hidden()
    page.get_by_role("link", name=re.compile("^Large")).tap()
    expect(heading).to_be_visible()
    expect(page.get_by_role("region", name="Large")).to_be_focused()
    page.locator(".ak-subdecks").get_by_role("link", name="Nouns").tap()
    expect(page.get_by_role("heading", name="Nouns")).to_be_visible()
    back = page.locator(".ak-deck .ak-back")
    expect(back).to_have_text("Large")
    back.tap()
    expect(back).to_have_text("Decks")
    back.tap()
    expect(heading).to_be_hidden()
    expect(page.get_by_role("main")).to_be_focused()
    assert site.errors == []


def test_a_deck_that_is_gone(site, hub) -> None:
    hub.phone(prepare=study_samples.few)
    page = _open(site, path="/study/decks/999")
    expect(page.get_by_text("This deck doesn’t exist any more")).to_be_visible()
    page.get_by_role("link", name="All decks").click()
    expect(_rows(page).first).to_be_visible()
