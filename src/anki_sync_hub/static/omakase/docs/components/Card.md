# Card

Holds one subject. A head and a foot are optional; a well is its quiet, borderless relative.

```html
<article class="om-card">
  <div class="om-card-head"><h3 class="om-heading">Review request</h3><span class="om-badge" data-tone="amber">Pending</span></div>
  <div class="om-card-body">…</div>
  <div class="om-card-foot">…</div>
</article>
<div class="om-well">…</div>
<ul class="om-list"><li>…</li></ul>
```

- Never a card inside a card. Use a rule, a `om-list`, or a card in a well.
- Lay cards out with `om-grid` and set `--om-min` to the narrowest width that still reads.
- A card has no hover unless the whole card opens something.

See it: [`examples/components/Card.html`](../../examples/components/Card.html)
