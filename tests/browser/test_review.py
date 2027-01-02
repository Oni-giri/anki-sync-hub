"""Today and the review, in a real browser against the real hub."""

from __future__ import annotations

import re
import time
from contextlib import suppress

import pytest
import study_samples
from anki import errors as anki_errors
from anki.collection import Collection
from browser_tools import until
from playwright.sync_api import expect
from study_hub import ALICE


def _ratings(site) -> list[int]:
    """What another Anki client gets."""
    phone = site.hub.phones[0]
    deadline = time.monotonic() + 8
    while True:
        # The sync server refuses a client while the app is syncing.
        with suppress(anki_errors.SyncError):
            site.hub.sync(phone)
        found = phone.db.list("SELECT ease FROM revlog ORDER BY id")
        if found or time.monotonic() > deadline:
            return found
        time.sleep(0.1)


def _front(page):
    return page.locator(".card")


def _start(site, size: str = "desktop"):
    page = site.page(size)
    page.goto(f"{site.address}/study/review")
    expect(page.get_by_role("button", name="Show answer")).to_be_focused()
    return page


def _answer(page, key: str) -> None:
    """Answer one card with the keyboard, as soon as the page is ready for it."""
    expect(page.get_by_role("button", name="Show answer")).to_be_focused()
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
    page.keyboard.press(key)


def test_a_full_review_with_the_keyboard_only(site, hub) -> None:
    hub.phone(prepare=study_samples.few)
    page = site.page()
    page.goto(f"{site.address}/study")
    expect(page.get_by_role("heading", name="3 cards today")).to_be_visible()
    page.keyboard.press("Space")
    expect(page).to_have_url(f"{site.address}/study/review")

    expect(_front(page)).to_contain_text("記憶")
    expect(page.locator(".ak-back-side")).to_be_hidden()
    # A number does nothing before the answer is open.
    page.keyboard.press("3")
    page.keyboard.press("Space")
    expect(page.get_by_role("heading", name="memory")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
    page.keyboard.press("4")

    frame = page.frame_locator("iframe")
    expect(frame.locator("body")).to_have_text("framed front")
    # A click into the card must not take the keys away.
    frame.locator("body").click()
    page.keyboard.press("Space")
    expect(frame.locator("body")).to_contain_text("framed back")
    frame.locator("body").click()
    page.keyboard.press("4")

    expect(_front(page)).to_contain_text("The [...] fox")
    page.keyboard.press("Enter")
    expect(_front(page)).to_contain_text("The quick fox")
    # Enter answers with Good, which has the focus.
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
    page.keyboard.press("Enter")
    # Good brings a new card back in ten minutes, and nothing else is left.
    expect(page.get_by_text("This is the last card, so it’s back already.")).to_be_visible()
    _answer(page, "4")
    expect(page.get_by_role("heading", name="You remembered 3 of 3 first time")).to_be_visible()
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Back to today")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Done for today")).to_be_visible()
    expect(page).to_have_url(f"{site.address}/study")
    assert _ratings(site) == [4, 4, 3, 4]
    assert site.errors == []


def test_a_full_review_on_a_phone(site, hub) -> None:
    hub.phone(prepare=study_samples.few)
    page = site.page("phone")
    page.goto(f"{site.address}/study")
    page.get_by_role("button", name="Start review").tap()
    for number in range(3):
        page.get_by_role("button", name="Show answer").tap()
        easy = page.get_by_role("button", name=re.compile("^Easy"))
        # An answer so soon would be a double tap on "Show answer".
        easy.tap()
        page.wait_for_timeout(350)
        if number == 0:
            box = easy.bounding_box()
            assert box["height"] >= 44 and box["width"] >= 44
        easy.tap()
    expect(page.get_by_role("heading", name="Done for today")).to_be_visible()
    page.get_by_role("button", name="Back to today").tap()
    assert _ratings(site) == [4, 4, 4]
    assert site.errors == []


def test_keys_that_are_pressed_twice_or_held_answer_once(site, hub) -> None:
    hub.phone(notes=3)
    page = _start(site)
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
    page.evaluate(
        """() => { for (let n = 0; n < 5; n++) document.activeElement.dispatchEvent(
        new KeyboardEvent("keydown", { key: "3", bubbles: true, cancelable: true })) }"""
    )
    expect(page.get_by_role("button", name="Show answer")).to_be_visible()
    expect(page.get_by_role("button", name="Show answer")).to_be_focused()
    # Enter is held down: the first press opens the answer, and the others must not choose one.
    page.keyboard.down("Enter")
    for _ in range(5):
        page.keyboard.down("Enter")
    page.keyboard.up("Enter")
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_visible()
    page.wait_for_timeout(600)
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_visible()
    page.get_by_role("button", name="Stop here").click()
    assert _ratings(site) == [3]


@pytest.mark.parametrize("arrives", [False, True])
def test_a_lost_connection_loses_nothing_and_counts_nothing_twice(site, hub, arrives) -> None:
    hub.phone(notes=2)
    page = _start(site)
    first = _front(page).inner_text()
    sent = []

    def cut(route) -> None:
        sent.append(route.request.post_data_json)
        if arrives and len(sent) == 1:
            # The hub saves the answer, and its response gets lost.
            route.fetch()
        route.abort()

    page.route("**/answers", cut)
    _answer(page, "4")
    alert = page.get_by_role("alert")
    expect(alert).to_contain_text("Your answer isn’t saved yet.")
    assert _front(page).inner_text().startswith(first)
    page.get_by_role("button", name="Try again").click()
    expect(alert).to_be_visible()
    # The answer is still there after a reload, which a phone can do by itself.
    page.reload()
    expect(alert).to_contain_text("Easy for “card 0”, from before.")

    page.unroute("**/answers")
    page.get_by_role("button", name="Try again").click()
    expect(_front(page)).to_contain_text("card 1")
    expect(alert).to_be_hidden()
    assert len({request["answerId"] for request in sent}) == 1
    page.get_by_role("button", name="Stop here").click()
    assert _ratings(site) == [4]


def test_answers_survive_a_restart_of_each_service(site, hub) -> None:
    hub.phone(notes=4)
    page = _start(site)
    for service in (site.mcp, site.web):
        service.stop()
        _answer(page, "4")
        expect(page.get_by_role("alert")).to_be_visible()
        service.start()
        page.get_by_role("button", name="Try again").click()
        expect(page.get_by_role("button", name="Show answer")).to_be_visible()
    hub.stop_server()
    _answer(page, "4")
    expect(page.get_by_role("button", name="Show answer")).to_be_visible()
    page.get_by_role("button", name="Stop here").click()
    expect(page.get_by_text("The sync service isn’t answering.")).to_be_visible()
    expect(page.get_by_text("3 answers not sent yet")).to_be_visible()
    hub.start_server()
    page.reload()
    expect(page.get_by_text("Synced just now")).to_be_visible()
    assert _ratings(site) == [4, 4, 4]


def test_undo_brings_the_card_back_with_its_answer_open(site, hub) -> None:
    hub.phone(notes=3)
    page = _start(site)
    expect(page.get_by_role("button", name="Undo")).to_be_disabled()
    _answer(page, "1")
    page.get_by_role("button", name="Undo again").click()
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
    expect(_front(page)).to_contain_text("card 0")
    page.keyboard.press("4")
    expect(_front(page)).to_contain_text("card 1")
    page.get_by_role("button", name="Stop here").click()
    assert _ratings(site) == [4]


def test_a_sign_in_that_ends_offers_the_answer_again(site, hub) -> None:
    hub.phone(notes=2)
    page = _start(site)
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_visible()
    with hub.database.connect() as db:
        db.execute("DELETE FROM sessions")
    page.keyboard.press("4")
    page.wait_for_url("**/?next=*")
    login = page.locator("#login-form")
    login.get_by_label("Username").fill("owner")
    login.get_by_label("Password").fill("correct horse battery staple")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/study/review")
    expect(page.get_by_role("alert")).to_contain_text("Easy for “card 0”, from before.")
    page.get_by_role("button", name="Try again").click()
    expect(_front(page)).to_contain_text("card 1")
    page.get_by_role("button", name="Stop here").click()
    assert _ratings(site) == [4]


def test_a_card_answered_on_another_device_is_skipped(site, hub) -> None:
    phone = hub.phone(notes=2)
    page = _start(site)
    page.keyboard.press("Space")
    card = phone.get_card(phone.find_cards("front:*0")[0])
    card.start_timer()
    phone.sched.answerCard(card, 4)
    hub.sync(phone)
    # The service starts again and pulls, and another tab is open.
    other = site.page()
    site.mcp.stop()
    site.mcp.start()
    other.goto(f"{site.address}/study")
    expect(other.get_by_role("heading", name="1 card left today")).to_be_visible()
    page.keyboard.press("3")
    expect(page.get_by_text("This card was already answered on another device.")).to_be_visible()
    expect(_front(page)).to_contain_text("card 1")
    page.get_by_role("button", name="Stop here").click()
    assert _ratings(site) == [4]


def test_learning_cards_come_back_by_themselves(site, hub) -> None:
    def short_steps(phone: Collection) -> None:
        # Anki otherwise shows cards up to 20 minutes early if nothing else is left.
        phone.set_config("collapseTime", 0)
        config = phone.decks.get_config(1)
        config["new"]["delays"] = [0.1, 90.0]
        phone.decks.update_config(config)

    phone = hub.phone(notes=1, prepare=short_steps)
    page = _start(site)
    _answer(page, "1")
    back = page.get_by_role("heading", name="1 card comes back in 1 minute")
    expect(back).to_be_visible()
    expect(page.get_by_role("button", name="Show answer")).to_be_focused(timeout=12000)
    if phone.sched.day_cutoff - time.time() < 5500:
        pytest.skip("The day ends before the card comes back again.")
    _answer(page, "3")
    # Anki adds up to five minutes, so that cards don't always come in the same order.
    later = re.compile(r"1 card comes back in 9\d minutes")
    expect(page.get_by_role("heading", name=later)).to_be_visible()
    expect(page.get_by_role("button", name="Undo")).to_be_disabled()
    page.get_by_role("button", name="Back to today").click()
    expect(page.get_by_text(later)).to_be_visible()
    expect(page.get_by_role("heading", name="Nothing to review today")).to_be_visible()


def test_states_around_the_review(site, hub) -> None:
    page = site.page()
    hub.database.set_sync_user_enabled(ALICE, False)
    page.goto(f"{site.address}/study")
    expect(page.get_by_role("heading", name="Create an account for Anki first")).to_be_visible()
    hub.database.set_sync_user_enabled(ALICE, True)
    page.reload()
    expect(page.get_by_role("heading", name="No cards yet")).to_be_visible()

    hub.phone(notes=0, prepare=study_samples.few)
    hub.database.create_sync_user("bob", "hash", "key")
    site.mcp.stop()
    site.mcp.start()
    page.reload()
    page.get_by_role("button", name="alice").click()
    expect(page.get_by_role("heading", name="3 cards today")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="3 cards today")).to_be_visible()
    expect(page.get_by_role("combobox", name="Account")).to_have_value(str(ALICE))

    site.mcp.stop()
    page.reload()
    expect(page.get_by_role("heading", name="No connection to the hub")).to_be_visible()
    site.mcp.start()
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name="3 cards today")).to_be_visible()
    page.goto(f"{site.address}/study/nowhere")
    expect(page.get_by_role("heading", name="This page doesn’t exist")).to_be_visible()


def test_the_first_visit_sets_the_time_zone_and_a_journey_asks(site, hub) -> None:
    hub.phone(notes=1)
    page = site.page()
    page.goto(f"{site.address}/study")
    expect(page.get_by_role("heading", name="1 card today")).to_be_visible()
    assert hub.database.runtime_state("timezone")[0] == "Europe/Riga"
    hub.database.set_runtime_state("timezone", "Europe/Lisbon")
    page.reload()
    expect(page.get_by_text("Your day starts at 4:00 in Lisbon. Use Riga instead?")).to_be_visible()
    page.get_by_role("button", name="Keep Lisbon").click()
    page.reload()
    expect(page.get_by_role("heading", name="1 card today")).to_be_visible()
    expect(page.get_by_text("Your day starts")).to_be_hidden()
    page.evaluate("localStorage.removeItem('study-zone-kept')")
    page.reload()
    page.get_by_role("button", name="Use Riga").click()
    expect(page.get_by_text("Your day starts")).to_be_hidden()
    assert hub.database.runtime_state("timezone")[0] == "Europe/Riga"


def test_the_theme_follows_the_system_until_it_is_chosen(site, hub) -> None:
    hub.phone(notes=1)
    page = site.page(theme="dark")
    page.goto(f"{site.address}/study")
    root = page.locator("html")
    expect(root).to_have_attribute("data-theme", "grove-dark")
    page.get_by_role("button", name="Use the light theme").click()
    expect(root).to_have_attribute("data-theme", "grove-light")
    page.reload()
    expect(root).to_have_attribute("data-theme", "grove-light")
    page.get_by_role("button", name="Use the dark theme").click()
    assert page.evaluate("localStorage.getItem('study-theme')") is None
    page.emulate_media(color_scheme="light")
    expect(root).to_have_attribute("data-theme", "grove-light")


def test_missing_images_say_so_and_come_later(site, hub) -> None:
    def picture(phone: Collection) -> None:
        note = phone.new_note(phone.models.by_name("Basic"))
        note["Front"], note["Back"] = 'look <img src="later.svg">', "back"
        phone.add_note(note, 1)

    hub.phone(prepare=picture)
    page = site.page()
    page.goto(f"{site.address}/study/review")
    expect(page.get_by_text(re.compile("Still downloading|This image is missing"))).to_be_visible()
    folder = hub.path / "study" / str(ALICE) / "collection.media"
    (folder / "later.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>'
    )
    image = page.locator(".card img")
    expect(image).to_be_visible(timeout=12000)
    until(page, "document.querySelector('.card img').naturalWidth === 9")
