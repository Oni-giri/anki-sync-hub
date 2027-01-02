# Count

Small figures: how many, how much it changed, which key to press.

```html
<h2 class="om-heading">Projects <span class="om-count">12</span></h2>
<span class="om-delta" data-tone="green"><!-- Omakase.icon('arrow-up', 12) -->2</span>
<kbd class="om-kbd">⌘K</kbd>
```

- `om-count` beside a heading, `om-delta` in the corner of a Metric, `om-kbd` inside a button or search.
- The arrow gives the direction. Use `green` when the change is good news and `neutral` otherwise; a falling number is not an error.

See it: [`examples/components/Count.html`](../../examples/components/Count.html)
