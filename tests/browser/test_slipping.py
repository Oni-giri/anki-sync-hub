"""Slipping and Progress, in a real browser against the real hub."""

from __future__ import annotations

import re

import study_samples
from browser_tools import synced
from playwright.sync_api import expect


def _open(site, size: str = "desktop"):
    page = site.page(size)
    page.goto(f"{site.address}/study/slipping")
    expect(page.get_by_role("heading", name="Slipping")).to_be_visible()
    return page


def _slipping(page):
    return page.locator(".ak-list > ul:not(.ak-sorted) > li")


def _sorted_out(page):
    return page.locator(".ak-sorted > li")


def _badge(page):
    return page.get_by_role("navigation", name="Main").first.locator("em")


def test_every_way_to_sort_a_card_out_and_back(site, hub) -> None:
    phone = hub.phone(prepare=study_samples.prototype)
    page = _open(site)
    expect(_slipping(page)).to_have_count(2)
    expect(_badge(page)).to_have_text("2")
    form = page.get_by_role("form", name="Rewrite this card")
    expect(form.get_by_role("heading", name="曖昧")).to_be_visible()
    expect(form.get_by_text("Forgotten 7 times · Japanese Core 2000")).to_be_visible()
    save = form.get_by_role("button", name="Save card")
    expect(save).to_be_disabled()

    # Rewritten: the next card opens, and the focus stays on the screen.
    form.get_by_label("Back").fill("vague")
    save.click()
    expect(_sorted_out(page)).to_have_text(re.compile("曖昧Rewritten"))
    expect(page.get_by_role("heading", name="Slipping")).to_be_focused()
    expect(form.get_by_role("heading", name="Brachial plexus")).to_be_visible()
    expect(_badge(page)).to_have_text("1")
    [note] = phone.find_notes("front:曖昧")
    assert synced(site, lambda phone: phone.get_note(note)["Back"]) == "vague"

    form.get_by_role("button", name="Set it aside").click()
    expect(page.get_by_text("Nothing is slipping.")).to_be_visible()
    expect(form).to_be_hidden()
    expect(_badge(page)).to_have_count(0)
    expect(_sorted_out(page)).to_have_count(2)
    assert synced(site, lambda phone: len(phone.find_cards("is:suspended"))) == 1

    # Each of them can be undone, also after looking at another screen.
    page.get_by_role("link", name="Progress").first.click()
    expect(page.get_by_role("heading", name=re.compile("You know"))).to_be_visible()
    page.get_by_role("link", name="Slipping").first.click()
    page.get_by_role("button", name="Bring back: Brachial plexus").click()
    expect(_slipping(page)).to_have_count(1)
    page.get_by_role("button", name="Undo: 曖昧").click()
    expect(_slipping(page)).to_have_count(2)
    expect(page.get_by_text("Sorted out")).to_be_hidden()
    expect(form.get_by_label("Back")).to_have_value(re.compile("^vague\n"))
    back = synced(site, lambda phone: phone.get_note(note)["Back"])
    assert back.startswith("vague<br>")
    assert synced(site, lambda phone: len(phone.find_cards("is:suspended"))) == 0

    form.get_by_role("button", name="Leave it as it is").click()
    expect(_sorted_out(page)).to_have_text(re.compile("曖昧Left as it is"))
    page.reload()
    expect(_slipping(page)).to_have_count(1)
    assert site.errors == []


def _paused(phone) -> None:
    study_samples.prototype(phone)
    [card] = phone.find_cards("front:曖昧")
    phone.sched.suspend_cards([card])
    phone.tags.bulk_add(phone.find_notes("front:曖昧"), "leech")


def test_a_card_that_anki_paused_on_a_phone(site, hub) -> None:
    hub.phone(prepare=_paused)
    page = _open(site, "phone")
    form = page.get_by_role("form", name="Rewrite this card")
    expect(form).to_be_hidden()
    page.get_by_role("link", name=re.compile("曖昧.*Paused by Anki")).tap()
    expect(form).to_be_focused()
    expect(form.get_by_text("Paused by Anki after 7 times forgotten")).to_be_visible()
    form.get_by_label("Back").fill("unclear")
    form.get_by_role("button", name="Save and bring back").tap()
    expect(form).to_be_hidden()
    expect(_slipping(page)).to_have_count(1)
    expect(_sorted_out(page)).to_have_text(re.compile("曖昧Rewritten"))

    def read(phone) -> tuple[str, int]:
        note = phone.get_note(phone.find_notes("front:曖昧")[0])
        return note["Back"], note.cards()[0].queue

    assert synced(site, read) == ("unclear", 2)
    page.get_by_role("link", name=re.compile("Brachial")).tap()
    form.get_by_role("link", name="Slipping").tap()
    expect(form).to_be_hidden()
    assert site.errors == []


def test_a_lost_connection_changes_nothing(site, hub) -> None:
    hub.phone(prepare=study_samples.prototype)
    page = _open(site)
    form = page.get_by_role("form", name="Rewrite this card")
    form.get_by_label("Back").fill("mine")
    site.web.stop()
    form.get_by_role("button", name="Save card").click()
    expect(form.get_by_role("alert")).to_contain_text("Your text is still here")
    form.get_by_role("button", name="Set it aside").click()
    expect(form.get_by_role("alert")).to_contain_text("Nothing was changed")
    expect(form.get_by_label("Back")).to_have_value("mine")
    site.web.start()
    form.get_by_role("button", name="Save card").click()
    expect(_sorted_out(page)).to_have_count(1)


def test_today_and_the_end_of_a_review_point_to_slipping_cards(site, hub) -> None:
    hub.phone(prepare=study_samples.prototype)
    page = site.page()
    for path in ("/study", "/study/done?since=0"):
        page.goto(f"{site.address}{path}")
        page.get_by_role("link", name=re.compile("2 cards keep slipping")).click()
        expect(_slipping(page)).to_have_count(2)
    assert site.errors == []


def test_progress_with_a_target(site, hub) -> None:
    def prepare(phone) -> None:
        study_samples.prototype(phone)
        phone.set_config("fsrs", True)

    hub.phone(prepare=prepare)
    page = site.page()
    page.goto(f"{site.address}/study/progress")
    expect(page.get_by_role("heading", name="You know 78 cards well")).to_be_visible()
    expect(page.get_by_text("Your target is 90%, so nothing needs to change.")).to_be_visible()
    expect(page.get_by_text("Target, 90%")).to_be_visible()
    expect(page.locator(".ak-recall li")).to_have_count(5)
    assert site.errors == []


def test_progress_without_a_history(site, hub) -> None:
    hub.phone(notes=2)
    page = site.page()
    page.goto(f"{site.address}/study/progress")
    expect(page.get_by_role("heading", name="Your first cards are growing")).to_be_visible()
    expect(page.get_by_text("There are no reviews this month yet.")).to_be_visible()
    expect(page.get_by_text("0%")).to_be_hidden()
    assert site.errors == []
