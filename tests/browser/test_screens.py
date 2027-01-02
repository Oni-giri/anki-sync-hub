"""Every screen, in each size and theme: no errors, no sideways scrolling, nothing too small."""

from __future__ import annotations

import pytest
import study_samples
from playwright.sync_api import expect

# Where each screen is, and what shows that it has its data.
SCREENS = {
    "today": ("/study", "84 cards today"),
    "review": ("/study/review", "Show answer"),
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


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desktop", "phone", "small"])
def test_screens_fit(site, hub, size: str, theme: str) -> None:
    hub.phone(prepare=study_samples.prototype)
    page = site.page(size, theme)
    for name, (path, text) in SCREENS.items():
        page.goto(f"{site.address}{path}")
        expect(page.get_by_text(text).first).to_be_visible()
        # Parts that fade in have their place by then.
        page.wait_for_timeout(400)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        assert page.evaluate(WIDE) == [], name
        if size != "desktop":
            assert page.evaluate(SMALL) == [], name
    assert site.errors == []
