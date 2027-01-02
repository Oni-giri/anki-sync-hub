"""Cards that try to do something, in a real browser."""

from __future__ import annotations

import json

import pytest
from anki.collection import Collection
from browser_tools import until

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
    import time

    phone.sync_media(hub.auth(phone))
    while phone.media_sync_status().active:
        time.sleep(0.05)


SHOW = """async ([face, side, dark]) => {
  const { SANDBOX, cardDocument, connectFrame } = await import("/assets/study/frame.js");
  document.querySelector("iframe")?.remove();
  window.played = []; window.keys = [];
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", SANDBOX);
  frame.width = 600;
  frame.height = 300;
  frame.srcdoc = cardDocument(face, side, {
    media: "/api/study/accounts/1/media/", dark, ink: "rgb(240, 240, 240)" });
  const loaded = new Promise((done) => (frame.onload = done));
  document.querySelector("main").append(frame);
  await loaded;
  return connectFrame(frame, {
    onKey: (event) => keys.push(event.key), onPlay: (sound) => played.push(sound),
    onFocus: () => document.querySelector("main").focus() }).heard;
}"""


def _open(site, **options):
    page = site.page(**options)
    page.add_init_script(
        "if (top === window) { window.calls = []; window.ran = (x) => calls.push(x) }"
    )
    page.goto(f"{site.address}/study")
    page.evaluate("document.querySelector('main').tabIndex = -1")
    return page


def _next(page) -> dict:
    return json.loads(page.evaluate("fetch('/api/study/accounts/1/next').then((r) => r.text())"))


# The page's policy stops scripts too. The sandbox has to hold without it.
@pytest.mark.parametrize(("dark", "policy"), [(False, True), (True, True), (False, False)])
def test_a_hostile_card_runs_nothing(site, hub, dark: bool, policy: bool) -> None:
    _get_media(hub, hub.phone(prepare=_hostile))
    page = _open(site, bypass_csp=not policy)
    face = _next(page)["card"]
    assert face["kind"] == "frame"
    for side in ("front", "back"):
        page.evaluate(SHOW, [face, side, dark])
        assert page.locator("iframe").get_attribute("sandbox") == "allow-same-origin"
        frame = page.frame_locator("iframe")
        for target in ("#link", "#away", "#svglink", "#submit"):
            frame.locator(target).first.click(force=True)
        page.wait_for_timeout(300)
        assert page.evaluate("calls") == []
        assert page.url == f"{site.address}/study"
        # The card is still there, in its own style.
        assert frame.locator("#link").first.inner_text() == "link"
        if not dark:
            assert (
                frame.locator("body").evaluate("(body) => getComputedStyle(body).color")
                == "rgb(1, 2, 3)"
            )
    assert page.evaluate("fetch('/api/status').then((r) => r.status)") == 200


def test_a_file_opened_by_itself_runs_nothing(site, hub) -> None:
    _get_media(hub, hub.phone(prepare=_hostile))
    page = _open(site)
    _next(page)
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
    face = _next(page)["card"]
    until(page, "fetch('/api/study/accounts/1/media/tall.svg').then((r) => r.ok)")
    heard = page.evaluate(SHOW, [face, "back", False])
    frame = page.frame_locator("iframe")
    buttons = frame.locator(".replay-button")
    if heard:
        for index in range(buttons.count()):
            buttons.nth(index).click()
        assert page.evaluate("played") == ["q:0", "a:0"]
    else:
        assert not buttons.first.is_visible()
    frame.locator("#qa").click()
    until(page, "document.activeElement === document.querySelector('main')")
    height = page.evaluate("document.querySelector('iframe').getBoundingClientRect().height")
    assert height > 900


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
    page = _open(site)
    face = _next(page)["card"]
    until(page, "fetch('/api/study/accounts/1/media/square.svg').then((answer) => answer.ok)")
    # Chromium also reports the requests that it blocks, but those have no answer.
    answered = []
    page.on("response", lambda answer: answered.append(answer.url))
    page.evaluate(SHOW, [face, "front", False])
    frame = page.frame_locator("iframe")
    assert frame.locator("#square").evaluate("(image) => image.naturalWidth") > 0
    for link in ("#ping", "#link", "#svg"):
        frame.locator(link).click(force=True)
    page.wait_for_timeout(300)
    calls = [url.split("/api/")[1] for url in answered if "/api/" in url]
    assert set(calls) == {"study/accounts/1/media/square.svg"}
    assert page.evaluate("fetch('/api/status').then((answer) => answer.status)") == 200


def test_links_are_gone_before_the_card_has_loaded(site, hub) -> None:
    _get_media(hub, hub.phone(prepare=_nosy))
    page = _open(site)
    face = _next(page)["card"]
    written = page.evaluate(
        """async (face) => {
          const { cardDocument } = await import("/assets/study/frame.js");
          return cardDocument(face, "front", { media: "/m/", dark: false, ink: "black" });
        }""",
        face,
    )
    assert "three" in written
    for gone in ("ping=", "xlink:href", 'name="fonts"', "<a href", 'href="#x"'):
        assert gone not in written
