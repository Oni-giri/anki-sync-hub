# Board

The same items as a table, grouped by where they stand.

```html
<div class="om-board">
  <section class="om-lane" aria-label="In progress">
    <h3 class="om-label"><span class="om-badge" data-tone="blue">In progress</span></h3>
    <article class="om-card">
      <button class="om-card-link">Form &amp; Field</button>
      <p class="om-muted">Website concepts</p>
      <div class="om-meta">…</div>
    </article>
  </section>
</div>
```

- One lane per status, in the order the work moves. Three to five lanes.
- A card carries a name, one line and a person. More than that belongs on the page it opens.
- Offer it beside Table with a SegmentedControl, and keep the same filters.

See it: [`examples/components/Board.html`](../../examples/components/Board.html)
