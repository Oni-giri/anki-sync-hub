# Website

A full public page: SiteNav, Hero with the product beneath it, Features, Faq and SiteFooter.

```html
<div class="om-app om-website" data-density="comfortable">
  <div class="om-site">
    <nav class="om-site-nav">…</nav>
    <main>
      <header class="om-hero">…</header>
      <figure class="om-showcase"><div class="om-proof">…</div></figure>
      <section class="om-site-section"><h2 class="om-site-heading">…</h2><div class="om-features">…</div></section>
      <section class="om-site-section"><h2 class="om-site-heading">…</h2><div class="om-faq">…</div></section>
    </main>
    <footer class="om-site-footer">…</footer>
  </div>
</div>
```

- `om-proof` is a still picture of the workspace built from the real components, so it changes with the style. Nothing in it reacts.
- One effect per page at most: a `Ground` behind the hero, or an `EdgeLight` to open or close with.
- Always `data-density="comfortable"`.
- Folio and its clients are examples. Replace the name, the mark and every claim with your own.

See it: [`examples/components/Website.html`](../../examples/components/Website.html)
