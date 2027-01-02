"""Every screen, in each size and theme: no errors, no sideways scrolling, nothing too small."""

from __future__ import annotations

import pytest
import study_samples
from playwright.sync_api import expect

# Where each screen is, and what shows that it has its data.
SCREENS = {
    "today": ("/study", "84 cards today"),
    "review": ("/study/review", "Show answer"),
    "decks": ("/study/decks", "1 card"),
    "add": ("/study/add", "Add a card"),
    "slipping": ("/study/slipping", "Forgotten 7 times"),
    "progress": ("/study/progress", "You know 78 cards well"),
}

# What is wider than the page, and what can't be hit with a finger.
WIDE = """() => [...document.querySelectorAll("#app *")]
  .filter((part) => part.getBoundingClientRect().right > innerWidth + 1
    && !part.closest(".ak-tip, .om-sr-only") && getComputedStyle(part).visibility !== "hidden")
  .map((part) => part.className || part.localName)"""
SMALL = """() => [...document.querySelectorAll("a, button, input, select, textarea")]
  .map((part) => [part, part.getBoundingClientRect()])
  .filter(([part, box]) => box.width && (box.height < 43.5 || box.width < 43.5)
    && !part.closest("p, li li, ol"))
  .map(([part, box]) => `${part.ariaLabel ?? part.textContent}: ${box.width}x${box.height}`)"""


def _check(page, size: str, name: str) -> None:
    # Parts that fade in have their place by then.
    page.wait_for_timeout(400)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    assert page.evaluate(WIDE) == [], name
    if size != "desktop":
        assert page.evaluate(SMALL) == [], name


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone", "small"])
def test_screens_fit(site, hub, size: str, theme: str) -> None:
    hub.phone(prepare=study_samples.prototype)
    page = site.page(size, theme)
    for name, (path, text) in SCREENS.items():
        page.goto(f"{site.address}{path}")
        expect(page.get_by_text(text).first).to_be_visible()
        _check(page, size, name)
    assert site.errors == []


def _long_names(phone) -> None:
    study_samples.prototype(phone)
    for deck in phone.decks.all_names_and_ids():
        phone.decks.rename(deck.id, f"{'Languages' * 6}::{deck.name} {'and more' * 9}")
    phone.db.execute("UPDATE notes SET flds = replace(flds, 'Patella', ?)", "Kneecap" * 30)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone", "small"])
def test_a_deck_with_long_names_and_its_edit_window_fit(site, hub, size: str, theme: str) -> None:
    phone = hub.phone(prepare=_long_names)
    top = phone.decks.id_for_name("Languages" * 6)
    page = site.page(size, theme)
    page.goto(f"{site.address}/study/decks/{top}")
    expect(page.locator(".ak-subdecks li")).to_have_count(6)
    _check(page, size, "a deck with subdecks")
    page.get_by_role("link", name="Human anatomy").click()
    card = page.locator(".ak-cards button").first
    card.scroll_into_view_if_needed()
    _check(page, size, "a subdeck with cards")
    card.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Front")).to_be_focused()
    _check(page, size, "the edit window")
    box = dialog.bounding_box()
    assert box["y"] >= 0
    assert box["y"] + box["height"] <= page.viewport_size["height"] + 1
    assert site.errors == []


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone", "small"])
def test_the_end_of_a_long_day_stays_readable(site, hub, size: str, theme: str) -> None:
    hub.phone(prepare=study_samples.long_day)
    page = site.page(size, theme)
    page.goto(f"{site.address}/study/done?since=0")
    expect(page.get_by_role("heading", name="You remembered 275 of 300 first time")).to_be_visible()
    expect(page.get_by_text("And 21 more.")).to_be_visible()
    plants = page.locator(".ak-plants")
    assert plants.locator("> i").count() == 300
    assert plants.bounding_box()["height"] < 500
    _check(page, size, "the end of a long day")
    assert site.errors == []
