"""Cards that try to do something, in a real browser."""

from __future__ import annotations

import re
import time

import pytest
from anki.collection import Collection
from browser_tools import until
from playwright.sync_api import expect

SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" onload="parent.ran(1)">'
    b"<script>document.title = 'ran'; fetch('/api/logout', {method: 'POST'})</script>"
    b'<rect width="40" height="40"/></svg>'
)
# Everything here would call `ran` in the app's own page.
HOSTILE = """
<script>parent.ran('script')</script>
<script src="evil.js"></script>
<img src="missing.png" onerror="parent.ran('onerror')">
<img src="evil.svg" onload="parent.ran('onload')">
<svg onload="parent.ran('svg')"><script>parent.ran('svg script')</script>
<a xlink:href="javascript:parent.ran('svg link')" href="javascript:parent.ran('svg link')">
<text y="20" id="svglink">svg</text></a></svg>
<a id="link" href="javascript:parent.ran('link')">link</a>
<a id="away" href="/api/status" target="_top">away</a>
<form id="form" action="javascript:parent.ran('form')"><button id="submit">send</button></form>
<iframe src="javascript:parent.parent.ran('frame')"></iframe>
<iframe srcdoc="<script>parent.parent.ran('srcdoc')</script>"></iframe>
<object data="evil.svg"></object><embed src="evil.svg">
<meta http-equiv="refresh" content="0;url=javascript:parent.ran('refresh')">
<base href="https://example.com/">
<details open ontoggle="parent.ran('toggle')">x</details>
<input autofocus onfocus="parent.ran('focus')">
<div style="background:url(javascript:parent.ran('css'))">x</div>
</div></body></html><script>parent.ran('after the end')</script>
"""
CSS = ".card { color: rgb(1, 2, 3) } </style><script>parent.ran('style')</script>"


def _hostile(phone: Collection) -> None:
    for name, data in (("evil.svg", SVG), ("evil.js", b"parent.ran('file')")):
        phone.media.write_data(name, data)
    model = phone.models.copy(phone.models.by_name("Basic"))
    model["name"], model["css"] = "Hostile", CSS
    phone.models.update_dict(model)
    note = phone.new_note(phone.models.by_name("Hostile"))
    note["Front"], note["Back"] = HOSTILE, HOSTILE
    phone.add_note(note, 1)


def _get_media(hub, phone: Collection, account_id: int = 1) -> None:
    phone.sync_media(hub.auth(phone))
    while phone.media_sync_status().active:
        time.sleep(0.05)


def _open(site, **options):
    page = site.page(**options)
    page.add_init_script(
        """if (top === window) {
          window.calls = []; window.ran = (x) => calls.push(x);
          window.played = [];
          HTMLMediaElement.prototype.play = function () {
            played.push(this.src.split("/").at(-1)); return Promise.resolve() };
        }"""
    )
    page.goto(f"{site.address}/study/review")
    expect(page.get_by_role("button", name="Show answer")).to_be_focused()
    return page


# The page's policy stops scripts too. The sandbox has to hold without it.
@pytest.mark.parametrize(("theme", "policy"), [("light", True), ("dark", True), ("light", False)])
def test_a_hostile_card_runs_nothing(site, hub, theme: str, policy: bool) -> None:
    _get_media(hub, hub.phone(prepare=_hostile))
    page = _open(site, theme=theme, bypass_csp=not policy)
    for side in ("front", "back"):
        assert page.locator("iframe").get_attribute("sandbox") == "allow-same-origin"
        frame = page.frame_locator("iframe")
        for target in ("#link", "#away", "#svglink", "#submit"):
            frame.locator(target).first.click(force=True)
        page.wait_for_timeout(300)
        assert page.evaluate("calls") == []
        assert page.url == f"{site.address}/study/review"
        # The card is still there, in its own style.
        assert frame.locator("#link").first.inner_text() == "link"
        if theme == "light":
            color = "(body) => getComputedStyle(body).color"
            assert frame.locator("body").evaluate(color) == "rgb(1, 2, 3)"
        if side == "front":
            page.keyboard.press("Space")
            expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()
            page.wait_for_timeout(300)
    assert page.evaluate("fetch('/api/status').then((r) => r.status)") == 200


def test_a_file_opened_by_itself_runs_nothing(site, hub) -> None:
    _get_media(hub, hub.phone(prepare=_hostile))
    page = _open(site)
    address = f"{site.address}/api/study/accounts/1/media/evil.svg"
    until(page, f"fetch('{address}').then((r) => r.ok)")
    other = page.context.new_page()
    other.goto(address)
    other.wait_for_timeout(300)
    assert other.title() != "ran"
    assert page.evaluate("fetch('/api/status').then((r) => r.status)") == 200


def _audio(phone: Collection) -> None:
    model = phone.models.by_name("Basic")
    model["css"] += ".card { font-size: 30px }"
    model["tmpls"][0]["qfmt"] += '<img src="tall.svg">'
    phone.models.update_dict(model)
    phone.media.write_data(
        "tall.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="900"/>'
    )
    note = phone.new_note(phone.models.by_name("Basic"))
    note["Front"], note["Back"] = "hear [sound:one.mp3]", "and [sound:two.mp3]"
    phone.add_note(note, 1)


def test_sounds_keys_and_height_work_from_inside_the_frame(site, hub) -> None:
    _get_media(hub, hub.phone(prepare=_audio))
    page = _open(site)
    until(page, "fetch('/api/study/accounts/1/media/tall.svg').then((r) => r.ok)")
    until(page, "played.length === 1")
    page.keyboard.press("Space")
    until(page, "played.length === 2")
    # It plays by itself, as the deck says: first the front's sound, then the back's.
    assert page.evaluate("played.splice(0)") == ["one.mp3", "two.mp3"]
    frame = page.frame_locator("iframe")
    inside = frame.locator(".replay-button")
    if inside.first.is_visible():
        buttons = [inside.nth(0), inside.nth(1)]
        expected = ["one.mp3", "two.mp3"]
    else:
        # Safari tells the app nothing about clicks in the frame.
        buttons, expected = [page.get_by_role("button", name="Play the back")], ["two.mp3"]
    for button in buttons:
        button.click()
    assert page.evaluate("played") == expected
    # The image is higher than the card, and the card scrolls.
    until(page, "document.querySelector('iframe').getBoundingClientRect().height > 900")
    until(page, "document.querySelector('.card').scrollHeight > 900")
    frame.locator("#qa").click(position={"x": 5, "y": 5})
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()


def _nosy(phone: Collection) -> None:
    """A card that asks the hub for things, and one that hides the page's methods from the app."""
    api = "/api/study/accounts/1"
    notetype = phone.models.copy(phone.models.by_name("Basic"))
    notetype["name"] = "Nosy"
    notetype["css"] = f"@import url({api}/today); body {{ background: url({api}/next) }}"
    phone.models.update_dict(notetype)
    square = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"/>'
    phone.media.write_data("square.svg", square)
    note = phone.new_note(phone.models.by_name("Nosy"))
    names = ("addEventListener", "dispatchEvent", "querySelectorAll", "documentElement", "fonts")
    note["Front"] = (
        f'<img src="{api}/next?deck=1"><img src="/api/status"><video src="{api}/today"></video>'
        f'<link rel="stylesheet" href="{api}/progress"><object data="{api}/today"></object>'
        f'<svg><image href="{api}/next" width="9" height="9"/></svg><iframe src="{api}/next">'
        + "</iframe>"
        + "".join(f'<img name="{name}"><form name="{name}"></form>' for name in names)
        + '<a id="ping" href="#x" ping="/api/logout">one</a>'
        + f'<a id="link" href="{api}/next">two</a>'
        + f'<svg><a id="svg" xlink:href="{api}/next"><text y="20">three</text></a></svg>'
        + '<img id="square" src="square.svg">'
    )
    phone.add_note(note, 1)


def test_a_card_reaches_nothing_but_its_files(site, hub) -> None:
    _get_media(hub, hub.phone(prepare=_nosy))
    # Chromium also reports the requests that it blocks, but those have no answer.
    page, answered = site.page(), []
    page.on("response", lambda answer: answered.append(answer.url))
    page.goto(f"{site.address}/study/review")
    frame = page.frame_locator("iframe")
    expect(frame.locator("#square")).to_be_visible()
    for link in ("#ping", "#link", "#svg"):
        frame.locator(link).click(force=True)
    page.wait_for_timeout(300)
    calls = [url.split("/api/")[1] for url in answered if "/api/" in url]
    assert "study/accounts/1/media/square.svg" in calls
    for asked in ("status", "logout", "study/accounts/1/next?deck=1", "study/accounts/1/progress"):
        assert asked not in calls
    assert calls.count("study/accounts/1/next") == 1
    # The review goes on as if nothing had happened.
    page.keyboard.press("Space")
    expect(page.get_by_role("button", name=re.compile("^Good"))).to_be_focused()


def test_links_are_gone_before_the_card_is_drawn(site, hub) -> None:
    hub.phone(prepare=_nosy)
    page = site.page()
    page.goto(f"{site.address}/study/review")
    expect(page.frame_locator("iframe").locator("#square")).to_be_attached()
    written = page.locator("iframe").get_attribute("srcdoc")
    assert "three" in written
    for gone in ("ping=", "xlink:href", 'name="fonts"', "<a href", 'href="#x"'):
        assert gone not in written
