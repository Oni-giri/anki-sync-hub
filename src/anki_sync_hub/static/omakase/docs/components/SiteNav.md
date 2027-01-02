# SiteNav

The bar at the top of a public page: the name on the left, a few places in the middle, one action on the right.

```html
<nav class="om-site-nav" aria-label="Main">
  <a class="om-site-brand" href="/">… Folio</a>
  <div class="om-site-links" id="site-links" popover onclick="this.hidePopover()"><a href="#workflow">Workflow</a><a href="#faq">FAQ</a></div>
  <a class="om-cta-main om-sm" href="/start">Open demo</a>
  <button class="om-site-menu" type="button" popovertarget="site-links" aria-label="Menu"></button>
</nav>
```

- Inside `om-site`. It starts and ends on the same lines as the page, and stays in view while the page scrolls.
- Two to four links. Below 55rem they move into the menu button, which draws itself. It is a native popover: it opens without a script, and Escape or a tap outside closes it. The `onclick` closes it after a link on the same page.
- Write each link once; the bar and the menu show the same ones. With one or two short links you can leave the button out, and they stay in the bar.

See it: [`examples/components/SiteNav.html`](../../examples/components/SiteNav.html)
